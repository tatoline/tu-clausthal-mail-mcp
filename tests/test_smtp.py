"""Exercise SMTP with a real loopback TLS upgrade and synthetic credentials."""

import socketserver
import ssl
import threading
from email import policy
from email.parser import BytesParser
from unittest.mock import patch

import pytest
import trustme

from tuc_mail_mcp import smtp
from tuc_mail_mcp.compose import Compose, build_message
from tuc_mail_mcp.config import Settings
from tuc_mail_mcp.connection import Connections, MailError, tls_context


class LoopbackSMTP(socketserver.BaseRequestHandler):
    def handle(self):
        sock = self.request
        lines = sock.makefile("rb")
        tls = False
        sock.sendall(b"220 loopback.invalid SMTP\r\n")
        try:
            while line := lines.readline():
                command, _, value = line.rstrip(b"\r\n").partition(b" ")
                self.server.commands.append(command)
                if command == b"ehlo":
                    response = (
                        b"250-loopback.invalid\r\n250 AUTH PLAIN LOGIN\r\n"
                        if tls
                        else b"250-loopback.invalid\r\n250 STARTTLS\r\n"
                    )
                elif command == b"STARTTLS":
                    sock.sendall(b"220 Upgrade\r\n")
                    lines.close()
                    sock = self.server.context.wrap_socket(sock, server_side=True)
                    lines = sock.makefile("rb")
                    tls = True
                    continue
                elif command == b"AUTH":
                    assert tls and value.startswith(b"PLAIN ")
                    response = (
                        b"535 Rejected\r\n" if self.server.reject_auth else b"235 Accepted\r\n"
                    )
                elif command == b"mail":
                    keyword, _, address = value.partition(b":")
                    assert (
                        tls
                        and keyword.lower() == b"from"
                        and address == b"<sender@example.net>"
                    )
                    response = b"250 Sender accepted\r\n"
                elif command == b"rcpt":
                    keyword, _, address = value.partition(b":")
                    assert keyword.lower() == b"to"
                    self.server.recipients.append(address)
                    response = (
                        b"550 Rejected\r\n"
                        if self.server.reject_recipient and b"blind" in value
                        else b"250 Recipient accepted\r\n"
                    )
                elif command == b"data":
                    sock.sendall(b"354 Message data follows\r\n")
                    wire = []
                    while (chunk := lines.readline()) != b".\r\n":
                        if not chunk:
                            return
                        wire.append(chunk)
                    self.server.wire = b"".join(wire)
                    if self.server.drop_response:
                        return
                    response = b"250 Queued\r\n"
                else:
                    response = b"500 Unknown command\r\n"
                sock.sendall(response)
        except (ConnectionResetError, ssl.SSLError):
            pass
        finally:
            lines.close()
            sock.close()


@pytest.fixture
def local_smtp(monkeypatch, tmp_path):
    ca = trustme.CA()
    certificate = tmp_path / "ca.pem"
    ca.cert_pem.write_to_path(certificate)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ca.issue_cert("127.0.0.1").configure_cert(context)
    real_smtp = smtp.smtplib.SMTP

    def trusted_context():
        client = tls_context()
        assert client.check_hostname and client.verify_mode == ssl.CERT_REQUIRED
        client.load_verify_locations(certificate)
        return client

    monkeypatch.setattr(smtp, "HOST", "127.0.0.1")
    monkeypatch.setattr(smtp, "tls_context", trusted_context)
    with socketserver.TCPServer(("127.0.0.1", 0), LoopbackSMTP) as server:
        server.context = context
        server.commands = []
        server.recipients = []
        server.wire = b""
        server.reject_auth = server.reject_recipient = server.drop_response = False
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.object(
                smtp.smtplib,
                "SMTP",
                side_effect=lambda host, port, **opts: real_smtp(
                    host, server.server_address[1], **opts
                ),
            ) as factory:
                yield server
                if factory.called:
                    factory.assert_called_with("127.0.0.1", 587, timeout=15)
        finally:
            server.shutdown()
            thread.join()


def submission():
    settings = Settings(TUC_USERNAME="fiction", TUC_PASSWORD="some-fake-password")
    message = build_message(
        "sender@example.net",
        Compose(
            to=["reader@example.net"],
            bcc=["blind@example.net"],
            subject="Seminar",
            body="Grüße",
        ),
    )
    return smtp.Submission(Connections(settings)), message


def test_smtp_starttls_before_credentials_and_bcc_envelope(local_smtp):
    service, message = submission()
    service.send(message)
    assert local_smtp.commands == [
        b"ehlo",
        b"STARTTLS",
        b"ehlo",
        b"AUTH",
        b"mail",
        b"rcpt",
        b"rcpt",
        b"data",
    ]
    assert local_smtp.recipients == [b"<reader@example.net>", b"<blind@example.net>"]
    parsed = BytesParser(policy=policy.default).parsebytes(local_smtp.wire)
    assert parsed["Bcc"] is None
    assert parsed.get_content().strip() == "Grüße"


def test_rejected_recipient_stops_before_data(local_smtp):
    local_smtp.reject_recipient = True
    service, message = submission()
    with pytest.raises(MailError, match="recipient 2"):
        service.send(message)
    assert b"data" not in local_smtp.commands


def test_dropped_result_is_ambiguous_and_never_retried(local_smtp):
    local_smtp.drop_response = True
    service, message = submission()
    with pytest.raises(MailError, match="did not confirm"):
        service.send(message)
    assert local_smtp.commands.count(b"data") == 1


def test_rejected_smtp_login_pauses_account(local_smtp):
    local_smtp.reject_auth = True
    service, message = submission()
    with pytest.raises(MailError, match="SMTP login rejected"):
        service.send(message)
    with pytest.raises(MailError, match="Login paused"):
        service.send(message)
    assert local_smtp.commands.count(b"AUTH") == 1
    assert b"mail" not in local_smtp.commands
