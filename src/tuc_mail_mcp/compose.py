"""Validate outbound mail and build its envelope, MIME and approval preview."""

import base64
import binascii
import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email import policy
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from .connection import MailError

MAX_FILES = 5
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_WIRE_BYTES = 3 * 1024 * 1024
MAX_BASE64 = ((MAX_FILE_BYTES + 2) // 3) * 4
BODY = 32000
HEADER_TEXT = r"^[^\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]*$"


def email_address(value: str) -> str:
    if not value.isascii() or any(ord(char) < 33 or ord(char) > 126 for char in value):
        raise ValueError("Supply a plain ASCII email address.")
    try:
        address = Address(addr_spec=value)
        if not address.username or not re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",
            address.domain,
            re.IGNORECASE,
        ):
            raise ValueError
        if address.addr_spec != value:
            raise ValueError
    except (ValueError, IndexError):
        raise ValueError("Supply a plain email address with a DNS domain.") from None
    return value


AddressText = Annotated[str, Field(min_length=3, max_length=254), AfterValidator(email_address)]
Subject = Annotated[str, Field(max_length=200, pattern=HEADER_TEXT)]
PlainBody = Annotated[
    str,
    Field(
        max_length=BODY,
        pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]*$",
    ),
]


class OutgoingFile(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    filename: str = Field(min_length=1, max_length=160, pattern=HEADER_TEXT)
    data_base64: str = Field(max_length=MAX_BASE64, repr=False)
    media_type: str = Field(
        default="application/octet-stream",
        max_length=100,
        pattern=r"^[a-zA-Z0-9!#$&^_.+-]+/[a-zA-Z0-9!#$&^_.+-]+$",
    )

    def decode(self) -> bytes:
        if "/" in self.filename or "\\" in self.filename or self.filename in {".", ".."}:
            raise MailError("Supply an attachment filename without a directory path.")
        try:
            return base64.b64decode(self.data_base64, validate=True)
        except (ValueError, binascii.Error):
            raise MailError("Attachment data must be valid base64.") from None


class Compose(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    to: list[AddressText] = Field(default_factory=list, max_length=25)
    cc: list[AddressText] = Field(default_factory=list, max_length=25)
    bcc: list[AddressText] = Field(default_factory=list, max_length=25)
    subject: Subject
    body: PlainBody
    attachments: list[OutgoingFile] = Field(default_factory=list, max_length=MAX_FILES)


@dataclass(frozen=True)
class Outgoing:
    sender: str
    recipients: tuple[str, ...]
    message_id: str
    wire: bytes
    preview: str


def safe_message_id(value: str | None) -> bool:
    return bool(value and re.fullmatch(r"<[!-;=?-~]{1,250}>", value))


def build_message(
    sender: str,
    message: Compose,
    *,
    draft: bool = False,
    reply_to: str | None = None,
    references: tuple[str, ...] = (),
) -> Outgoing:
    recipients = tuple(dict.fromkeys([*message.to, *message.cc, *message.bcc]))
    if not draft and not recipients:
        raise MailError("Add at least one recipient before sending.")
    if len(recipients) > 25:
        raise MailError("Use at most 25 distinct recipients.")
    email = EmailMessage(policy=policy.SMTP)
    email["From"] = sender
    if message.to:
        email["To"] = ", ".join(message.to)
    if message.cc:
        email["Cc"] = ", ".join(message.cc)
    if draft and message.bcc:
        email["Bcc"] = ", ".join(message.bcc)
    email["Subject"] = message.subject
    email["Date"] = format_datetime(datetime.now(UTC))
    identifier = make_msgid(domain=sender.split("@", 1)[1])
    email["Message-ID"] = identifier
    if reply_to and safe_message_id(reply_to):
        email["In-Reply-To"] = reply_to
        email["References"] = " ".join(
            dict.fromkeys([*(r for r in references[-20:] if safe_message_id(r)), reply_to])
        )
    email.set_content(
        message.body.replace("\r\n", "\n").replace("\r", "\n"), cte="quoted-printable"
    )
    files: list[str] = []
    size = 0
    for attachment in message.attachments:
        data = attachment.decode()
        size += len(data)
        if size > MAX_FILE_BYTES:
            raise MailError("Attachments exceed 2 MiB in total.")
        maintype, subtype = attachment.media_type.lower().split("/")
        if maintype in {"message", "multipart"}:
            raise MailError(
                "Structured MIME attachments must be supplied as application/octet-stream."
            )
        email.add_attachment(
            data, maintype=maintype, subtype=subtype, filename=attachment.filename
        )
        digest = hashlib.sha256(data).hexdigest()
        files.append(
            f"{attachment.filename} ({attachment.media_type}, {len(data)} bytes, SHA-256 {digest})"
        )
    wire = email.as_bytes()
    if len(wire) > MAX_WIRE_BYTES:
        raise MailError("The encoded message exceeds 3 MiB.")
    preview = (
        f"From: {sender}\nTo: {', '.join(message.to)}\nCc: {', '.join(message.cc) or '(none)'}"
        f"\nBcc: {', '.join(message.bcc) or '(none)'}\nSubject: {message.subject}"
        f"\nAttachments: {'; '.join(files) or '(none)'}\n\n{message.body}"
    )
    return Outgoing(sender, recipients, identifier, wire, preview)
