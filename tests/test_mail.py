from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from imapclient.imapclient import literal
from imapclient.response_types import BodyData
from test_mime import PLAIN, TREE

from tuc_mail_mcp import mime
from tuc_mail_mcp.config import Settings
from tuc_mail_mcp.connection import MailError
from tuc_mail_mcp.mail import HEADER, THREAD_HEADER, Mailbox
from tuc_mail_mcp.models import MessageId
from tuc_mail_mcp.search import criteria


@pytest.fixture
def box():
    service = Mailbox(Settings(TUC_USERNAME="sample", TUC_PASSWORD="fiction"))
    client = MagicMock()
    client.select_folder.return_value = {b"UIDVALIDITY": 5}
    client.search.return_value = [1, 2, 3, 4]
    links = {1: "", 2: "References: <1@demo>", 3: "In-Reply-To: <2@demo>", 4: ""}

    def fetch(uids, fields):
        assert all(
            f in {"FLAGS", "BODYSTRUCTURE"} or f.startswith("BODY.PEEK[") for f in fields
        )
        section = THREAD_HEADER if THREAD_HEADER in str(fields) else HEADER
        return {
            uid: {
                b"FLAGS": (),
                b"BODYSTRUCTURE": TREE if uid == 2 else PLAIN,
                f"BODY[{section}]<0>".encode(): f"Subject: Same\r\nMessage-ID: <{uid}@demo>\r\n{links.get(uid, '')}\r\n".encode(),
                b"BODY[1.1]<0>": b"hello",
                b"BODY[2]<0>": b"ZGVtbw==",
            }
            for uid in uids
        }

    client.fetch.side_effect = fetch
    key = MessageId(account=service.account, folder="INBOX", uidvalidity=5, uid=2)
    with patch("tuc_mail_mcp.connection.IMAPClient", return_value=client):
        yield service, client, key
    assert all(
        call.kwargs == {"readonly": True} for call in client.select_folder.call_args_list
    )


def test_criteria():
    keys = criteria('a" (b)', "ö", None, "abc", date(2025, 1, 1), date(2025, 1, 2), False)
    assert keys == [
        "FROM",
        b'a" (b)',
        "TEXT",
        b"abc",
        "OR",
        "TO",
        "ö".encode(),
        "CC",
        "ö".encode(),
        "SINCE",
        date(2025, 1, 1),
        "BEFORE",
        date(2025, 1, 3),
        "SEEN",
    ]
    assert all(isinstance(k, literal) for k in keys if isinstance(k, bytes))
    with pytest.raises(MailError):
        criteria(None, None, None, None, date.today(), date.min, None)


def test_folders_status(box):
    service, client, _ = box
    client.list_folders.return_value = [((b"\\Noselect",), b"/", "Studium/Übung")]
    folder = service.list_folders()[0]
    assert folder.name == "Studium/Übung" and not folder.selectable
    client.folder_status.return_value = {b"MESSAGES": 9, b"UNSEEN": 3}
    assert service.get_mailbox_status().unread == 3


def test_pagination(box):
    service, client, _ = box
    page = service.get_unread_emails(limit=2)
    assert [m.id.uid for m in page.messages] == [4, 3]
    client.search.return_value = [1, 2]
    assert service.get_unread_emails(before=page.before).before is None
    client.search.assert_called_with(["UNSEEN", "UID", "1:2"], charset=None)


def test_attachment_filter_never_downloads(box):
    service, client, key = box
    page = service.search_emails(subject="Übung", has_attachments=True)
    assert [m.id for m in page.messages] == [key]
    assert client.search.call_args.kwargs["charset"] == "UTF-8"
    for call in client.fetch.call_args_list:
        assert all(
            f in {"FLAGS", "BODYSTRUCTURE"} or "HEADER.FIELDS" in f for f in call.args[1]
        )
    client.search.return_value = list(range(1, 120))
    page = service.search_emails(has_attachments=True)
    assert not page.messages and page.before.uid == 20


def test_thread(box):
    service, _, key = box
    result = service.get_email_thread(key)
    assert {m.id.uid for m in result.messages} == {1, 2, 3}
    assert result.scanned == 4 and not result.truncated


def test_body_and_download(box, monkeypatch):
    service, client, key = box
    assert service.read_email(key).body == "hello"
    assert service.list_attachments(key)[0].filename == "Prüfung.pdf"
    assert "PEEK[2]" not in str(client.fetch.call_args_list)
    assert service.get_attachment(key, "2").data_base64 == "ZGVtbw=="
    with pytest.raises(MailError):
        service.get_attachment(key, "1.1")
    monkeypatch.setattr(mime, "MAX_ATTACHMENT", 2)
    with pytest.raises(MailError, match="exceeds"):
        service.get_attachment(key, "2")
    monkeypatch.setattr(mime, "MAX_WIRE", 2)
    client.fetch.reset_mock()
    with pytest.raises(MailError, match="too large"):
        service.get_attachment(key, "2")
    assert client.fetch.call_count == 1


@pytest.mark.parametrize("change", [{"uidvalidity": 3}, {"account": "f" * 24}])
def test_stale_or_foreign(box, change):
    service, client, key = box
    with pytest.raises(MailError):
        service.read_email(key.model_copy(update=change))
    client.fetch.assert_not_called()


@pytest.mark.parametrize("nil_first", [False, True])
def test_nil_text_section_preserves_other_text(box, nil_first):
    service, client, key = box
    fetch = client.fetch.side_effect
    plain = (*PLAIN[:6], 5, 1)
    spacer = (*PLAIN[:6], 2, 1)

    def multipart(uids, fields):
        rows = fetch(uids, fields)
        row = rows[key.uid]
        parts = (spacer, plain) if nil_first else (plain, spacer)
        row[b"BODYSTRUCTURE"] = BodyData.create((*parts, b"MIXED"))
        row[b"BODY[1]<0>"] = None if nil_first else b"hello"
        row[b"BODY[2]<0>"] = b"hello" if nil_first else None
        return rows

    client.fetch.side_effect = multipart
    result = service.read_email(key)
    assert result.body == "hello"
    assert result.truncated


@pytest.mark.parametrize("bad", [None, b"x" * 52, "invalid"])
def test_unavailable_or_invalid_only_body_fails(box, bad):
    service, client, key = box
    fetch = client.fetch.side_effect

    def invalid(uids, fields):
        rows = fetch(uids, fields)
        rows[key.uid][b"BODY[1.1]<0>"] = bad
        return rows

    client.fetch.side_effect = invalid
    with pytest.raises(MailError):
        service.read_email(key)
