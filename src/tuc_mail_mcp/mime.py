"""Interpret IMAP BODYSTRUCTURE and decode selected sections without rendering HTML."""

import base64
import binascii
import quopri
import re
from dataclasses import dataclass
from email import policy
from email.header import decode_header, make_header
from email.parser import BytesHeaderParser
from email.utils import collapse_rfc2231_value, decode_params, parsedate_to_datetime, unquote
from html.parser import HTMLParser
from typing import Any

from .connection import MailError
from .models import Attachment, MessageId, Summary

MAX_HEADER = 16384
MAX_BODY = 262144
MAX_ATTACHMENT = 1048576
MAX_WIRE = 1500000
ALLOWED = {"application/pdf", "text/plain", "text/csv", "image/jpeg", "image/png"}
TRANSFER = {"base64", "quoted-printable", "7bit", "8bit", "binary"}
IDS = re.compile(r"<[^<>\s]{1,512}>")


def clean(value: str) -> str:
    return value.encode("utf-8", "replace").decode().replace("\x00", "\ufffd")


def headers(key: MessageId, raw: bytes, flags: tuple[bytes, ...]) -> Summary:
    msg = BytesHeaderParser(policy=policy.default).parsebytes(raw[:MAX_HEADER])

    def field(name: str) -> str:
        try:
            return clean(", ".join(map(str, msg.get_all(name, []))))
        except (ValueError, LookupError, IndexError, AttributeError, TypeError):
            return ""

    try:
        date = parsedate_to_datetime(field("Date")).isoformat()
    except (ValueError, TypeError, OverflowError):
        date = None
    ids = IDS.findall(field("Message-ID"))
    return Summary(
        id=key,
        sender=field("From"),
        recipients=field("To"),
        cc=field("Cc"),
        subject=field("Subject"),
        date=date,
        unread=b"\\seen" not in [f.lower() for f in flags],
        message_id=ids[0] if ids else None,
        in_reply_to=IDS.findall(field("In-Reply-To")),
        references=IDS.findall(field("References")),
        headers_truncated=len(raw) > MAX_HEADER,
    )


def string(value: Any) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value or "")


def params(items: tuple[Any, ...] | None) -> dict[str, str]:
    if not items:
        return {}
    pairs = [
        (string(k).lower(), string(v)) for k, v in zip(items[::2], items[1::2], strict=True)
    ]
    result = {}
    for name, value in decode_params([("type", ""), *pairs])[1:]:
        decoded = unquote(collapse_rfc2231_value(value))
        try:
            decoded = str(make_header(decode_header(decoded)))
        except (LookupError, ValueError, binascii.Error):
            pass
        result[name] = clean(decoded)
    return result


@dataclass(frozen=True)
class Part:
    section: str
    media: str
    encoding: str
    size: int
    charset: str
    filename: str | None
    inline: bool

    def metadata(self) -> Attachment:
        return Attachment(
            part=self.section,
            filename=self.filename,
            media_type=self.media,
            encoded_bytes=self.size,
            inline=self.inline,
            downloadable=(
                self.media in ALLOWED and self.size <= MAX_WIRE and self.encoding in TRANSFER
            ),
        )


def parts(tree: tuple[Any, ...]) -> tuple[list[Part], list[Part]]:
    """Return preferred body sections and separate files, including inline images."""
    files: list[Part] = []
    count = 0

    def walk(node: tuple[Any, ...], path: str, attached: bool = False) -> list[Part]:
        nonlocal count
        count += 1
        if count > 128 or path.count(".") > 16:
            raise MailError("Message has too many MIME parts or nesting levels.")
        if isinstance(node[0], list):
            group = string(node[1]).lower()
            disposition = node[3] if len(node) > 3 else None
            attached = attached or bool(
                disposition and string(disposition[0]).lower() == "attachment"
            )
            children = [
                walk(
                    child,
                    f"{path}.{i}" if path else str(i),
                    attached or (group == "related" and i > 1),
                )
                for i, child in enumerate(node[0], 1)
            ]
            if group == "alternative":
                choices = [c for c in children if c]
                return min(choices, key=lambda c: c[0].media != "text/plain", default=[])
            return [p for child in children for p in child]
        media = f"{string(node[0])}/{string(node[1])}".lower()
        index = 11 if media == "message/rfc822" else 9 if media.startswith("text/") else 8
        disposition = node[index] if len(node) > index else None
        kind = string(disposition[0]).lower() if disposition else ""
        attributes = params(node[2])
        filename = (
            params(disposition[1]).get("filename") if disposition else None
        ) or attributes.get("name")
        part = Part(
            path or "1",
            media,
            string(node[5]).lower(),
            int(node[6]),
            attributes.get("charset", "utf-8"),
            filename,
            kind == "inline",
        )
        if (
            attached
            or filename
            or kind == "attachment"
            or media not in {"text/plain", "text/html"}
        ):
            files.append(part)
            return []
        return [part]

    return walk(tree, ""), files


class PlainHTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hidden = 0
        self.output: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "head", "template"}:
            self.hidden += 1
        if tag in {"br", "p", "div", "li", "tr", "h1", "h2", "h3"}:
            self.output.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "head", "template"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.output.append(data)


def decode(part: Part, data: bytes, partial: bool = False) -> bytes:
    if part.encoding == "quoted-printable":
        return quopri.decodestring(data)
    if part.encoding == "base64":
        compact = b"".join(data.split())
        if partial:
            compact = compact[: len(compact) // 4 * 4]
        try:
            return base64.b64decode(compact, validate=True)
        except binascii.Error:
            raise MailError("Invalid base64 MIME data.") from None
    if part.encoding not in TRANSFER:
        raise MailError("Unsupported MIME transfer encoding.")
    return data


def body_text(part: Part, data: bytes, partial: bool) -> str:
    raw = decode(part, data, partial)
    try:
        text = raw.decode(part.charset, "replace")
    except (LookupError, ValueError, TypeError):
        text = raw.decode("utf-8", "replace")
    if part.media == "text/html":
        parser = PlainHTML()
        parser.feed(text)
        parser.close()
        text = "".join(parser.output)
    return clean(text).strip()
