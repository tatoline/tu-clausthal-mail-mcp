"""Build IMAP search keys. All free text travels as length-delimited literals."""

from datetime import date, timedelta

from imapclient.imapclient import literal

from .connection import MailError


def criteria(
    sender: str | None,
    recipient: str | None,
    subject: str | None,
    keywords: str | None,
    start: date | None,
    end: date | None,
    unread: bool | None,
) -> list[str | bytes | date]:
    if end and (end == date.max or (start and start > end)):
        raise MailError("Invalid date range.")
    keys: list[str | bytes | date] = []
    for name, value in (("FROM", sender), ("SUBJECT", subject), ("TEXT", keywords)):
        if value:
            keys.extend([name, literal(value.encode())])
    if recipient:
        address = literal(recipient.encode())
        keys.extend(["OR", "TO", address, "CC", address])
    if start:
        keys.extend(["SINCE", start])
    if end:
        keys.extend(["BEFORE", end + timedelta(days=1)])
    if unread is not None:
        keys.append("UNSEEN" if unread else "SEEN")
    return keys or ["ALL"]
