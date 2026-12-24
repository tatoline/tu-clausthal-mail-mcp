"""Mailbox changes and outgoing mail, independent of how the user approves them."""

import base64
import re
from collections.abc import Callable
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses
from typing import Annotated, Literal

from imapclient import IMAPClient
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import mime
from .compose import (
    MAX_FILE_BYTES,
    MAX_WIRE_BYTES,
    AddressText,
    Compose,
    Outgoing,
    OutgoingFile,
    build_message,
    safe_message_id,
)
from .connection import MailError
from .mail import HEADER, Mailbox, fetch_one, payload, peek
from .models import FolderName, MessageId, Summary
from .smtp import Submission

WRITE_SCOPE = "mail.write"


class WriteSettings(BaseModel):
    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)
    sender: AddressText | None = Field(default=None, alias="TUC_EMAIL")
    drafts: FolderName | None = Field(default=None, alias="TUC_DRAFTS_FOLDER")
    sent: FolderName | None = Field(default=None, alias="TUC_SENT_FOLDER")
    trash: FolderName | None = Field(default=None, alias="TUC_TRASH_FOLDER")
    save_sent: bool = Field(default=True, alias="TUC_SAVE_SENT")

    @field_validator("sender", mode="before")
    @classmethod
    def empty_sender(cls, value: str | None) -> str | None:
        return value or None


class WriteResult(BaseModel):
    status: Literal[
        "sent", "draft_saved", "updated", "moved", "folder_created", "folder_renamed"
    ]
    message_id: str | None = None
    email_id: MessageId | None = None
    folder: str | None = None
    sent_copy_saved: bool | None = None
    draft_trashed: bool | None = None


def addresses(value: str) -> list[str]:
    return [address for _, address in getaddresses([value]) if address]


def editable(**values: object) -> Compose:
    try:
        return Compose.model_validate(values)
    except ValidationError:
        raise MailError(
            "This message has invalid or unsupported recipients, headers, body or attachments."
        ) from None


def part_file(filename: str, data: bytes, kind: str) -> OutgoingFile:
    try:
        return OutgoingFile(
            filename=filename,
            data_base64=base64.b64encode(data).decode("ascii"),
            media_type=kind,
        )
    except ValidationError:
        raise MailError(
            "This message contains an unsupported attachment name, size or content type."
        ) from None


class WriteMailbox:
    def __init__(self, mail: Mailbox, settings: WriteSettings):
        self.mail = mail
        self.settings = settings
        self.submission = Submission(mail.connections)

    @property
    def sender(self) -> str:
        if not self.settings.sender:
            raise MailError("Set TUC_EMAIL to the primary email address of this mailbox.")
        return self.settings.sender

    def special_folder(
        self, client: IMAPClient, role: Literal["drafts", "sent", "trash"]
    ) -> str:
        configured = getattr(self.settings, role)
        label = b"\\" + role.title().encode("ascii")
        available = {
            name: {flag.lower() for flag in flags}
            for flags, _, name in client.list_folders()
            if b"\\noselect" not in {flag.lower() for flag in flags}
        }
        if configured and configured in available:
            return str(configured)
        matches = [name for name, flags in available.items() if label.lower() in flags]
        if len(matches) == 1 and not configured:
            return str(matches[0])
        raise MailError(f"Set TUC_{role.upper()}_FOLDER to an exact selectable folder name.")

    def folder(self, role: Literal["drafts", "sent", "trash"]) -> str:
        with self.mail.connections.open() as client:
            return self.special_folder(client, role)

    def compose(self, message: Compose, *, draft: bool = False) -> Outgoing:
        return build_message(self.sender, message, draft=draft)

    def replace_draft(self, message: Compose, previous: Summary) -> Outgoing:
        """Keep the original parent when replacing a draft, not the old draft's own ID."""
        if previous.headers_truncated:
            raise MailError("Draft headers are too large to preserve the reply thread safely.")
        if not previous.in_reply_to:
            return self.compose(message, draft=True)
        if len(previous.in_reply_to) != 1 or not safe_message_id(previous.in_reply_to[0]):
            raise MailError("Cannot safely identify the parent of this reply draft.")
        return build_message(
            self.sender,
            message,
            draft=True,
            reply_to=previous.in_reply_to[0],
            references=tuple(previous.references),
        )

    def store_draft(
        self,
        message: Outgoing,
        folder: str,
        previous: MessageId | None = None,
    ) -> WriteResult:
        with self.mail.connections.open() as client:
            if previous:
                self.require_draft(client, previous)
                fetch_one(client, previous.uid, ["FLAGS"])
            response = client.append(folder, message.wire, [b"\\Draft", b"\\Seen"])
        match = re.search(rb"\[APPENDUID (\d+) (\d+)\]", response or b"", re.IGNORECASE)
        ref = None
        if match:
            ref = MessageId(
                account=self.mail.account,
                folder=folder,
                uidvalidity=int(match[1]),
                uid=int(match[2]),
            )
        return WriteResult(
            draft_trashed=self.trash_draft(previous),
            status="draft_saved",
            email_id=ref,
            message_id=message.message_id,
            folder=folder,
        )

    def submit(self, message: Outgoing, draft: MessageId | None = None) -> WriteResult:
        if draft:
            with self.mail.connections.open() as client:
                self.require_draft(client, draft)
                fetch_one(client, draft.uid, ["FLAGS"])
        self.submission.send(message)
        result = WriteResult(status="sent", message_id=message.message_id)
        if self.settings.save_sent:
            try:
                with self.mail.connections.open() as client:
                    folder = self.special_folder(client, "sent")
                    # Some SMTP deployments file a copy automatically.
                    self.mail.select(client, folder)
                    if not client.search(["HEADER", "Message-ID", message.message_id]):
                        client.append(folder, message.wire, [b"\\Seen"])
                result.sent_copy_saved = True
            except MailError:
                result.sent_copy_saved = False
        result.draft_trashed = self.trash_draft(draft)
        return result

    def trash_draft(self, draft: MessageId | None) -> bool | None:
        if not draft:
            return None
        try:
            self.move_to_trash(draft)
        except MailError:
            return False
        return True

    def summary(self, key: MessageId, *, reply_to: bool = False) -> tuple[Summary, list[str]]:
        section = HEADER.replace("(FROM ", "(FROM REPLY-TO ") if reply_to else HEADER
        size = mime.MAX_HEADER + 1
        with self.mail.connections.open() as client:
            self.mail.select(client, key.folder, key)
            row = fetch_one(client, key.uid, ["FLAGS", peek(section, size)])
            raw = payload(row, section, size)
            summary = mime.headers(key, raw, row[b"FLAGS"])
        targets: list[str] = []
        if reply_to:
            try:
                header = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
                targets = addresses(str(header.get("Reply-To", "")))
            except (ValueError, KeyError, TypeError):
                raise MailError("Could not parse the original Reply-To header.") from None
        return summary, targets

    def raw(self, client: IMAPClient, key: MessageId, limit: int) -> bytes:
        size = int(fetch_one(client, key.uid, ["RFC822.SIZE"])[b"RFC822.SIZE"])
        if size < 1 or size > limit:
            raise MailError("The original message exceeds the supported size.")
        count = size + 1
        raw = payload(fetch_one(client, key.uid, [peek("", count)]), "", count)
        if len(raw) != size:
            raise MailError("The original message was incomplete.")
        return raw

    def reply(
        self,
        key: MessageId,
        body: str,
        reply_all: bool,
        files: list[OutgoingFile],
        *,
        draft: bool = False,
    ) -> Outgoing:
        sender = self.sender
        original, targets = self.summary(key, reply_to=True)
        if original.headers_truncated:
            raise MailError(
                "The original headers are too large to determine reply recipients safely."
            )
        if draft and not safe_message_id(original.message_id):
            raise MailError("A threaded reply draft requires a valid original Message-ID.")
        to = targets or addresses(original.sender)
        if not to:
            raise MailError("Could not determine a reply recipient.")
        cc: list[str] = []
        if reply_all:
            seen = {sender.lower(), *(address.lower() for address in to)}
            for address in addresses(original.recipients) + addresses(original.cc):
                if address.lower() not in seen:
                    cc.append(address)
                    seen.add(address.lower())
        subject = original.subject
        if not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"
        message = editable(to=to, cc=cc, subject=subject, body=body, attachments=files)
        return build_message(
            sender,
            message,
            draft=draft,
            reply_to=original.message_id,
            references=tuple(original.references or original.in_reply_to),
        )

    def forward(
        self,
        key: MessageId,
        recipients: list[str],
        note: str,
        include_original: bool,
    ) -> Outgoing:
        sender = self.sender
        original = self.mail.read_email(key)
        headers = original.headers
        subject = headers.subject
        if not subject.lower().startswith(("fw:", "fwd:")):
            subject = f"Fwd: {subject}"
        note = (
            f"{note}\n\n--- Forwarded message ---\nFrom: {headers.sender}\n"
            f"Date: {headers.date or '(unknown)'}\nSubject: {headers.subject}\nTo: {headers.recipients}"
        )
        files = []
        if include_original:
            with self.mail.connections.open() as client:
                self.mail.select(client, key.folder, key)
                files.append(
                    part_file(
                        "forwarded-message.eml",
                        self.raw(client, key, MAX_FILE_BYTES),
                        "application/octet-stream",
                    )
                )
            note += "\n\nThe complete original message and its attachments are included as forwarded-message.eml."
        else:
            note += f"\n\n{original.body}"
            if original.truncated:
                raise MailError(
                    "The original body is truncated. Use the complete original attachment if it fits."
                )
        return build_message(
            sender, editable(to=recipients, subject=subject, body=note, attachments=files)
        )

    def require_draft(self, client: IMAPClient, key: MessageId) -> None:
        if key.folder != self.special_folder(client, "drafts"):
            raise MailError("Select a message from the configured Drafts folder.")
        self.mail.select(client, key.folder, key)

    def read_draft(self, key: MessageId) -> Outgoing:
        sender = self.sender
        with self.mail.connections.open() as client:
            self.require_draft(client, key)
            raw = self.raw(client, key, MAX_WIRE_BYTES)
        try:
            original = BytesParser(policy=policy.default).parsebytes(raw)
            body = original.get_body(preferencelist=("plain", "html"))
            text = body.get_content(errors="replace") if body else ""
            if body and body.get_content_type() == "text/html":
                parser = mime.PlainHTML()
                parser.feed(text)
                parser.close()
                text = "".join(parser.output)
            files: list[OutgoingFile] = []
            for attachment in original.iter_attachments():
                filename = attachment.get_filename()
                data = attachment.get_payload(decode=True)
                if len(files) >= 5 or not filename or not isinstance(data, bytes):
                    raise MailError(
                        "This draft contains an attachment that cannot be sent safely."
                    )
                files.append(part_file(filename, data, attachment.get_content_type()))
            message = editable(
                to=addresses(str(original.get("To", ""))),
                cc=addresses(str(original.get("Cc", ""))),
                bcc=addresses(str(original.get("Bcc", ""))),
                subject=str(original.get("Subject", "")),
                body=text,
                attachments=files,
            )
            return build_message(
                sender,
                message,
                reply_to=str(original.get("In-Reply-To", "")),
                references=tuple(mime.IDS.findall(str(original.get("References", "")))),
            )
        except MailError:
            raise
        except (ValueError, TypeError, LookupError, KeyError, IndexError):
            raise MailError("The stored draft could not be decoded.") from None

    def flags(
        self, key: MessageId, *, read: bool | None = None, starred: bool | None = None
    ) -> WriteResult:
        with self.mail.connections.open() as client:
            self.mail.select(client, key.folder, key, readonly=False)
            fetch_one(client, key.uid, ["FLAGS"])
            flags = [(b"\\Seen", read), (b"\\Flagged", starred)]
            add = [name for name, enabled in flags if enabled is True]
            remove = [name for name, enabled in flags if enabled is False]
            if add:
                client.add_flags([key.uid], add, silent=True)
            if remove:
                client.remove_flags([key.uid], remove, silent=True)
        return WriteResult(status="updated", email_id=key, folder=key.folder)

    def move(self, key: MessageId, destination: str) -> WriteResult:
        same = key.folder == destination or (
            key.folder.upper() == destination.upper() == "INBOX"
        )
        if same:
            raise MailError("Choose a destination other than the current folder.")
        with self.mail.connections.open() as client:
            self.mail.select(client, key.folder, key, readonly=False)
            fetch_one(client, key.uid, ["FLAGS"])
            if client.has_capability("MOVE"):
                client.move([key.uid], destination)
            elif client.has_capability("UIDPLUS"):
                client.copy([key.uid], destination)
                try:
                    client.delete_messages([key.uid], silent=True)
                    client.uid_expunge([key.uid])
                except Exception:
                    raise MailError(
                        "A copy was created. Check both folders before attempting another move."
                    ) from None
            else:
                raise MailError(
                    "Exchange does not offer a safe UID-based move for this folder."
                )
        return WriteResult(status="moved", folder=destination)

    def move_to_trash(self, key: MessageId) -> WriteResult:
        return self.move(key, self.folder("trash"))

    def create_folder(self, folder: str) -> WriteResult:
        with self.mail.connections.open() as client:
            client.create_folder(folder)
        return WriteResult(status="folder_created", folder=folder)

    def rename_folder(self, current: str, destination: str) -> WriteResult:
        if current == destination or "INBOX" in {current.upper(), destination.upper()}:
            raise MailError("Choose distinct folder names other than INBOX.")
        with self.mail.connections.open() as client:
            client.rename_folder(current, destination)
        return WriteResult(status="folder_renamed", folder=destination)


Recipients = Annotated[list[AddressText], Field(min_length=1, max_length=25)]
Files = Annotated[list[OutgoingFile], Field(max_length=5)]
Operation = Callable[[], WriteResult]
