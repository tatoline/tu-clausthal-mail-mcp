"""Exercise the installed stdio interface against a loopback TLS IMAP fixture."""

import asyncio
import base64
import re
import socketserver
import ssl
import sys
import threading

import pytest
import trustme
from imapclient.imap_utf7 import encode
from mcp import Client, StdioServerParameters

FOLDER = "Übungen"
SUBJECT = 'İzmir "Seminar" (A)'
HEADERS = b"Subject: Seminar\r\nMessage-ID: <demo@example.invalid>\r\n\r\n"
STRUCTURE = (
    b'(("TEXT" "PLAIN" ("CHARSET" "UTF-8") NIL NIL "8BIT" 5 1) '
    b'("APPLICATION" "PDF" NIL NIL NIL "BASE64" 8 NIL '
    b'("ATTACHMENT" ("FILENAME" "demo.pdf"))) "MIXED")'
)


class Fixture(socketserver.StreamRequestHandler):
    def line(self, data):
        self.wfile.write(data + b"\r\n")

    def handle(self):
        self.line(b"* OK fictional mailbox")
        while raw := self.rfile.readline():
            tag, cmd = raw.rstrip().split(b" ", 1)
            self.server.commands.append(cmd.split()[0])
            if cmd == b"CAPABILITY":
                self.line(
                    b"* CAPABILITY IMAP4rev1" + (b" AUTH=PLAIN" if self.server.plain else b"")
                )
            elif cmd == b"AUTHENTICATE PLAIN":
                self.line(b"+ ")
                assert (
                    base64.b64decode(self.rfile.readline())
                    == b"\0tu-clausthal\\fiction\0sample-only"
                )
            elif cmd == rb'LOGIN "tu-clausthal\\fiction" "sample-only"':
                pass
            elif cmd.startswith(b"LIST "):
                self.line(b'* LIST () "/" "' + encode(FOLDER) + b'"')
            elif cmd.startswith(b"STATUS "):
                self.line(b'* STATUS "' + encode(FOLDER) + b'" (MESSAGES 1 UNSEEN 1)')
            elif cmd == b'EXAMINE "' + encode(FOLDER) + b'"':
                self.line(b"* 1 EXISTS")
                self.line(b"* OK [UIDVALIDITY 77] valid")
            elif cmd.startswith(b"UID SEARCH "):
                if b"SUBJECT" in cmd:
                    assert b"CHARSET UTF-8" in cmd.upper()
                    assert cmd.endswith(b"{%d}" % len(SUBJECT.encode()))
                    self.line(b"+ ready")
                    assert self.rfile.readline() == SUBJECT.encode() + b"\r\n"
                self.line(b"* SEARCH 42")
            elif cmd == b"UID FETCH 42 (BODYSTRUCTURE)":
                self.line(b"* 1 FETCH (UID 42 BODYSTRUCTURE " + STRUCTURE + b")")
            elif cmd.startswith(b"UID FETCH 42 "):
                match = re.search(rb"BODY\.PEEK\[(.*?)\]<0\.(\d+)>", cmd)
                assert match, cmd
                section = match[1]
                self.server.sections.append(section)
                data = (
                    HEADERS
                    if section.startswith(b"HEADER.FIELDS")
                    else {b"1": b"hello", b"2": b"ZGVtbw=="}[section]
                )
                data = data[: int(match[2])]
                self.line(
                    b"* 1 FETCH (UID 42 FLAGS () BODY[" + section + b"]<0> {%d}" % len(data)
                )
                self.line(data + b")")
            elif cmd == b"LOGOUT":
                self.line(b"* BYE done")
                self.line(tag + b" OK logout")
                return
            else:
                self.line(tag + b" BAD unexpected command")
                raise AssertionError(cmd.split()[0])
            self.line(tag + b" OK done")


# Redirect only this test process to the fixture. Keep normal certificate checks.
BOOTSTRAP = """
import sys
from tuc_mail_mcp import connection
from tuc_mail_mcp.__main__ import main
real = connection.IMAPClient
port, ca = int(sys.argv[1]), sys.argv[2]
def connect(host, **options):
    options["port"] = port
    options["ssl_context"].load_verify_locations(cafile=ca)
    return real("127.0.0.1", **options)
connection.IMAPClient = connect
sys.argv = ["tuc-mail", "stdio"]
sys.exit(main())
"""


@pytest.mark.parametrize("plain", [False, True])
def test_all_tools_over_stdio_and_tls(tmp_path, plain):
    ca = trustme.CA()
    certificate = tmp_path / "test-ca.pem"
    ca.cert_pem.write_to_path(certificate)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ca.issue_cert("127.0.0.1").configure_cert(context)

    async def exercise(server):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-c", BOOTSTRAP, str(server.server_address[1]), str(certificate)],
            env={"TUC_USERNAME": "fiction", "TUC_PASSWORD": "sample-only"},
        )
        async with Client(params, read_timeout_seconds=10) as client:

            async def call(name, **args):
                result = await client.call_tool(name, args)
                assert not result.is_error, result
                return result.structured_content

            assert (await call("check_connection"))["connected"]
            assert FOLDER in str(await call("list_folders"))
            assert (await call("get_mailbox_status", folder=FOLDER))["unread"] == 1
            page = await call(
                "search_emails", folder=FOLDER, subject=SUBJECT, has_attachments=True
            )
            key = page["messages"][0]["id"]
            assert key["uidvalidity"] == 77
            await call("list_recent_emails", folder=FOLDER)
            await call("get_unread_emails", folder=FOLDER)
            await call("get_email_thread", email_id=key)
            assert "demo.pdf" in str(await call("list_attachments", email_id=key))
            assert all(s.startswith(b"HEADER.FIELDS") for s in server.sections)
            assert (await call("read_email", email_id=key))["body"] == "hello"
            assert b"2" not in server.sections
            assert (await call("get_attachment", email_id=key, part="2"))[
                "data_base64"
            ] == "ZGVtbw=="
            assert server.sections[-1] == b"2"
            assert set(server.commands) == {
                b"CAPABILITY",
                b"AUTHENTICATE" if plain else b"LOGIN",
                b"LIST",
                b"STATUS",
                b"EXAMINE",
                b"UID",
                b"LOGOUT",
            }

    with socketserver.TCPServer(("127.0.0.1", 0), Fixture) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        server.plain = plain
        server.commands = []
        server.sections = []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            asyncio.run(exercise(server))
        finally:
            server.shutdown()
            thread.join()
