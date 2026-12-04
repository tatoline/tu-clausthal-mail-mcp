from base64 import b64encode

import pytest
from imapclient.response_types import BodyData

from tuc_mail_mcp.connection import MailError
from tuc_mail_mcp.mime import MAX_HEADER, body_text, decode, headers, parts
from tuc_mail_mcp.models import MessageId

KEY = MessageId(account="0" * 24, folder="INBOX", uidvalidity=2, uid=1)
PLAIN = (b"TEXT", b"PLAIN", (b"CHARSET", b"iso-8859-9"), None, None, b"quoted-printable", 50, 1)
HTML = (b"TEXT", b"HTML", None, None, None, b"8BIT", 90, 1)
PDF = (
    b"APPLICATION",
    b"PDF",
    None,
    None,
    None,
    b"BASE64",
    8,
    None,
    (b"ATTACHMENT", (b"filename*", b"utf-8''Pr%C3%BCfung.pdf")),
)
IMAGE = (b"IMAGE", b"PNG", None, b"<icon>", None, b"BASE64", 4, None, (b"INLINE", None))
TREE = BodyData.create(((PLAIN, HTML, b"ALTERNATIVE"), PDF, IMAGE, b"MIXED"))


def test_multipart():
    body, files = parts(TREE)
    assert [p.section for p in body] == ["1.1"]
    assert body_text(body[0], b"=DDstanbul", False) == "İstanbul"
    assert files[0].filename == "Prüfung.pdf"
    assert files[1].metadata().inline
    assert decode(files[0], b64encode(b"demo")) == b"demo"
    with pytest.raises(MailError):
        decode(files[0], b"broken")


def test_html():
    part = parts(HTML)[0][0]
    text = body_text(
        part,
        b'<head>title</head><script>bad()</script><img src="https://example.invalid"><p>A &amp; B</p>',
        False,
    )
    assert text == "A & B"


def test_headers():
    raw = b"Subject: =?utf-8?Q?Gr=C3=BC=C3=9Fe?=\r\nDate: Tue, 4 Mar 2025 10:30:00 +0100\r\nReferences: <a@test> <b@test>\r\n"
    summary = headers(KEY, raw, (b"\\Seen",))
    assert summary.subject == "Grüße" and not summary.unread
    assert summary.date == "2025-03-04T10:30:00+01:00"
    assert summary.references == ["<a@test>", "<b@test>"]
    assert summary.sender == "" and summary.message_id is None
    broken = headers(KEY, b"Date: invalid\r\n" + b"x" * MAX_HEADER, ())
    assert broken.headers_truncated and broken.date is None


def test_partial_base64_and_unknown_charset():
    part = parts(
        (b"TEXT", b"PLAIN", (b"CHARSET", b"unknown-charset"), None, None, b"BASE64", 999999, 1)
    )[0][0]
    assert body_text(part, b"YWJjZA", True) == "abc"


def test_excessive_parts_are_rejected():
    with pytest.raises(MailError, match="too many"):
        parts(([PLAIN] * 129, b"MIXED"))
