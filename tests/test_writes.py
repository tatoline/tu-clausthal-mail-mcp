import asyncio
from email import policy
from email.parser import BytesParser
from unittest.mock import patch

import pytest
from mcp import Client, MCPError
from mcp.types import ElicitResult
from pydantic import ValidationError

from tuc_mail_mcp.compose import Compose, build_message
from tuc_mail_mcp.config import Settings
from tuc_mail_mcp.connection import MailError
from tuc_mail_mcp.mail import HEADER, Mailbox
from tuc_mail_mcp.models import Message, MessageId, Summary
from tuc_mail_mcp.server import local_server
from tuc_mail_mcp.write_mail import WriteMailbox, WriteSettings
from tuc_mail_mcp.write_tools import Actions, register_writes

MESSAGE = {
    "to": ["recipient@example.net"],
    "cc": ["copy@example.net"],
    "bcc": ["private@example.net"],
    "subject": "Seminar in İzmir",
    "body": "Grüße!\n\nSee the attachment.",
    "attachments": [
        {"filename": "Übung.txt", "media_type": "text/plain", "data_base64": "aGVsbG8="}
    ],
}


def writable(**options):
    settings = Settings(TUC_USERNAME="fiction", TUC_PASSWORD="test-only")
    return WriteMailbox(
        Mailbox(settings), WriteSettings(TUC_EMAIL="sender@example.net", **options)
    )


def test_message_envelope_and_draft():
    mail = writable()
    message = Compose.model_validate(MESSAGE)
    outgoing = mail.compose(message)
    parsed = BytesParser(policy=policy.default).parsebytes(outgoing.wire)
    assert parsed["Bcc"] is None
    assert parsed["Subject"] == MESSAGE["subject"]
    assert parsed.get_body().get_content().startswith("Grüße!")
    assert outgoing.recipients == (
        "recipient@example.net",
        "copy@example.net",
        "private@example.net",
    )
    attachment = next(parsed.iter_attachments())
    assert attachment.get_filename() == "Übung.txt"
    assert attachment.get_payload(decode=True) == b"hello"
    assert "private@example.net" in outgoing.preview
    draft = BytesParser(policy=policy.default).parsebytes(
        mail.compose(message, draft=True).wire
    )
    assert draft["Bcc"] == "private@example.net"


@pytest.mark.parametrize(
    "changes",
    [
        {"to": ["Victim <recipient@example.net>"]},
        {"to": ["wrong@example.net\r\nBcc: other@example.net"]},
        {"to": ["not-an-address"]},
        {"subject": "re:\r\nFrom: other@example.net"},
        {"from": "other@example.net"},
    ],
)
def test_invalid_mail(changes):
    with pytest.raises(ValidationError):
        Compose.model_validate(MESSAGE | changes)


@pytest.mark.parametrize(
    "attachment",
    [
        {"filename": "../private.txt", "data_base64": "aGVsbG8="},
        {"filename": "test.txt", "data_base64": "not base64"},
        {"filename": "test.txt", "data_base64": "AAAA", "media_type": "multipart/mixed"},
    ],
)
def test_invalid_attachment(attachment):
    with pytest.raises(MailError):
        build_message(
            "sender@example.net",
            Compose.model_validate(MESSAGE | {"attachments": [attachment]}),
        )


@pytest.mark.parametrize(
    "accepted,value", [("accept", True), ("accept", False), ("decline", None), ("cancel", None)]
)
def test_mcp_confirmation(accepted, value):
    async def run():
        mail = writable(TUC_SAVE_SENT=False)
        server = local_server(mail.mail)
        register_writes(server, mail)
        prompts = []

        async def answer(_context, params):
            prompts.append(params.message)
            return ElicitResult(
                action=accepted, content={"approve": value} if value is not None else None
            )

        with patch.object(mail.submission, "send") as send:
            async with Client(server, elicitation_callback=answer) as client:
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                assert len(tools) == 23
                assert not tools["send_email"].annotations.read_only_hint
                assert tools["confirm_mail_action"].annotations.destructive_hint
                assert set(tools["confirm_mail_action"].input_schema["properties"]) == {
                    "action_id"
                }
                prepared = await client.call_tool("send_email", {"message": MESSAGE})
                send.assert_not_called()
                assert not prepared.is_error
                args = {"action_id": prepared.structured_content["action_id"]}
                result = await client.call_tool("confirm_mail_action", args)
                assert len(prompts) == 1 and "Bcc: private@example.net" in prompts[0]
                if value:
                    assert not result.is_error and result.structured_content["status"] == "sent"
                    send.assert_called_once()
                    used = await client.call_tool("confirm_mail_action", args)
                    assert used.is_error and len(prompts) == 1
                else:
                    assert result.is_error
                    send.assert_not_called()

    asyncio.run(run())


def test_no_client_approval_support_cannot_send():
    async def run():
        mail = writable(TUC_SAVE_SENT=False)
        server = local_server(mail.mail)
        register_writes(server, mail)
        with patch.object(mail.submission, "send") as send:
            async with Client(server) as client:
                prepared = await client.call_tool("send_email", {"message": MESSAGE})
                with pytest.raises(MCPError, match="form elicitation"):
                    await client.call_tool(
                        "confirm_mail_action",
                        {"action_id": prepared.structured_content["action_id"]},
                    )
                send.assert_not_called()

    asyncio.run(run())


def test_remote_scope_is_required_before_mail_access():
    mail = writable()
    with patch.object(mail, "summary") as summary:
        with pytest.raises(MailError, match="mail.write"):
            Actions(mail, remote=True).set_email_flags(
                MessageId(account="0" * 24, folder="INBOX", uidvalidity=1, uid=1),
                read=True,
            )
        summary.assert_not_called()


def test_expiry_and_cancel(monkeypatch):
    action = Actions(writable(), remote=False)
    monkeypatch.setattr("tuc_mail_mcp.write_tools.monotonic", lambda: 10)
    first = action.send_email(Compose.model_validate(MESSAGE))
    second = action.send_email(Compose.model_validate(MESSAGE))
    assert action.cancel_mail_action(first.action_id) == {"cancelled": True}
    with pytest.raises(MailError):
        action.lookup(first.action_id)
    monkeypatch.setattr("tuc_mail_mcp.write_tools.monotonic", lambda: 400)
    with pytest.raises(MailError):
        action.lookup(second.action_id)


def test_mailbox_writes_use_valid_uid_and_safe_move():
    mail = writable()
    key = MessageId(account=mail.mail.account, folder="INBOX", uidvalidity=5, uid=7)
    with patch("tuc_mail_mcp.connection.IMAPClient") as imap:
        client = imap.return_value
        client.select_folder.return_value = {b"UIDVALIDITY": 5}
        client.fetch.return_value = {7: {b"FLAGS": ()}}
        client.has_capability.side_effect = lambda name: name in {"UIDPLUS", "AUTH=PLAIN"}
        assert mail.flags(key, read=True, starred=False).status == "updated"
        client.select_folder.assert_called_once_with("INBOX", readonly=False)
        client.add_flags.assert_called_once_with([7], [b"\\Seen"], silent=True)
        client.remove_flags.assert_called_once_with([7], [b"\\Flagged"], silent=True)
        assert mail.move(key, "Archive").folder == "Archive"
        client.copy.assert_called_once_with([7], "Archive")
        client.delete_messages.assert_called_once_with([7], silent=True)
        client.uid_expunge.assert_called_once_with([7])
        client.expunge.assert_not_called()
        with pytest.raises(MailError, match="UIDVALIDITY"):
            mail.move(key.model_copy(update={"uidvalidity": 4}), "Archive")
        assert client.copy.call_count == 1


def test_sent_copy_failure_is_separate_from_delivery():
    mail = writable()
    message = mail.compose(Compose.model_validate(MESSAGE))
    with (
        patch.object(mail.submission, "send") as sent,
        patch("tuc_mail_mcp.connection.IMAPClient") as imap,
    ):
        imap.return_value.list_folders.return_value = []
        result = mail.submit(message)
        sent.assert_called_once_with(message)
        assert result.status == "sent" and result.sent_copy_saved is False


def test_reply_all_uses_reply_to_and_preserves_thread():
    mail = writable()
    key = MessageId(account=mail.mail.account, folder="INBOX", uidvalidity=1, uid=2)
    raw = (
        b"From: sender-of-original@example.net\r\nReply-To: reply@example.net\r\n"
        b"To: sender@example.net, other@example.net\r\nCc: other@example.net\r\n"
        b"Subject: Lab\r\nMessage-ID: <original@example.net>\r\n"
        b"References: <prior@example.net>\r\n\r\n"
    )
    section = HEADER.replace("(FROM ", "(FROM REPLY-TO ")
    with patch("tuc_mail_mcp.connection.IMAPClient") as imap:
        client = imap.return_value
        client.select_folder.return_value = {b"UIDVALIDITY": 1}
        client.fetch.return_value = {2: {b"FLAGS": (), f"BODY[{section}]<0>".encode(): raw}}
        message = mail.reply(key, "Thanks.", True, [])
    parsed = BytesParser(policy=policy.default).parsebytes(message.wire)
    assert parsed["To"] == "reply@example.net"
    assert parsed["Cc"] == "other@example.net"
    assert parsed["In-Reply-To"] == "<original@example.net>"
    assert parsed["References"] == "<prior@example.net> <original@example.net>"


def test_replace_draft_and_send_from_exchange():
    mail = writable(
        TUC_SAVE_SENT=False, TUC_DRAFTS_FOLDER="Entwürfe", TUC_TRASH_FOLDER="Papierkorb"
    )
    previous = MessageId(account=mail.mail.account, folder="Entwürfe", uidvalidity=5, uid=7)
    draft = mail.compose(Compose.model_validate(MESSAGE), draft=True)
    with (
        patch("tuc_mail_mcp.connection.IMAPClient") as imap,
        patch.object(mail.submission, "send") as send,
    ):
        client = imap.return_value
        client.list_folders.return_value = [((), b"/", "Entwürfe"), ((), b"/", "Papierkorb")]
        client.select_folder.return_value = {b"UIDVALIDITY": 5}
        client.append.return_value = b"[APPENDUID 5 8] APPEND completed"
        client.fetch.return_value = {
            uid: {
                b"FLAGS": (b"\\Draft",),
                b"RFC822.SIZE": len(draft.wire),
                b"BODY[]<0>": draft.wire,
            }
            for uid in (7, 8)
        }
        result = mail.store_draft(draft, "Entwürfe", previous)
        client.append.assert_called_once_with("Entwürfe", draft.wire, [b"\\Draft", b"\\Seen"])
        client.move.assert_called_once_with([7], "Papierkorb")
        assert result.draft_trashed and result.email_id.uid == 8
        outgoing = mail.read_draft(result.email_id)
        assert b"Bcc:" not in outgoing.wire and "private@example.net" in outgoing.recipients
        assert mail.submit(outgoing, result.email_id).draft_trashed
        send.assert_called_once_with(outgoing)


def test_forward_reads_original_mime_only_when_explicit():
    mail = writable()
    key = MessageId(account=mail.mail.account, folder="INBOX", uidvalidity=1, uid=2)
    summary = Summary(
        id=key,
        sender="original@example.net",
        recipients="sender@example.net",
        cc="",
        subject="Lab",
        date=None,
        unread=True,
        message_id="<test@example.net>",
        in_reply_to=[],
        references=[],
        headers_truncated=False,
    )
    body = Message(headers=summary, body="Text for review", truncated=False, attachments=[])
    raw = b"Subject: Lab\r\n\r\nFull contents"
    with (
        patch.object(mail.mail, "read_email", return_value=body),
        patch("tuc_mail_mcp.connection.IMAPClient") as imap,
    ):
        inline = mail.forward(key, ["reader@example.net"], "FYI", False)
        assert "Text for review" in inline.preview
        imap.assert_not_called()
        client = imap.return_value
        client.select_folder.return_value = {b"UIDVALIDITY": 1}
        client.fetch.return_value = {2: {b"RFC822.SIZE": len(raw), b"BODY[]<0>": raw}}
        full = mail.forward(key, ["reader@example.net"], "FYI", True)
    parsed = BytesParser(policy=policy.default).parsebytes(full.wire)
    assert next(parsed.iter_attachments()).get_payload(decode=True) == raw
    assert "complete original" in full.preview


def test_mailbox_organization_does_not_require_sender():
    mail = Mailbox(Settings(TUC_USERNAME="fiction", TUC_PASSWORD="test-only"))
    actions = Actions(WriteMailbox(mail, WriteSettings()), remote=False)
    assert "Projects" in actions.create_folder("Projects").preview
    with pytest.raises(MailError, match="TUC_EMAIL"):
        actions.send_email(Compose.model_validate(MESSAGE))
