"""Shared mailbox identifiers, input limits and structured results."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

FolderName = Annotated[str, Field(min_length=1, max_length=512, pattern=r"^[^\x00-\x1f\x7f]+$")]
Term = Annotated[str, Field(min_length=1, max_length=256, pattern=r"^[^\x00-\x1f\x7f]+$")]
Limit = Annotated[int, Field(ge=1, le=25)]
Number = Annotated[int, Field(ge=1, le=4294967295)]
Section = Annotated[str, Field(pattern=r"^[1-9][0-9]*(\.[1-9][0-9]*)*$", max_length=128)]


class MessageId(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    account: str = Field(pattern=r"^[0-9a-f]{24}$")
    folder: FolderName
    uidvalidity: Number
    uid: Number


class Folder(BaseModel):
    name: str
    selectable: bool
    flags: list[str]


class Status(BaseModel):
    messages: int
    unread: int


class Summary(BaseModel):
    id: MessageId
    sender: str
    recipients: str
    cc: str
    subject: str
    date: str | None
    unread: bool
    message_id: str | None
    in_reply_to: list[str]
    references: list[str]
    headers_truncated: bool


class SearchPage(BaseModel):
    messages: list[Summary]
    before: MessageId | None


class Attachment(BaseModel):
    part: Section
    filename: str | None
    media_type: str
    encoded_bytes: int
    inline: bool
    downloadable: bool


class Download(BaseModel):
    attachment: Attachment
    size_bytes: int
    data_base64: str


class Message(BaseModel):
    headers: Summary
    body: str
    truncated: bool
    attachments: list[Attachment]


class Thread(BaseModel):
    messages: list[Summary]
    scanned: int
    truncated: bool
