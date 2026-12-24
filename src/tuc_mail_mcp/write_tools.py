"""Bind each approved operation to the exact action prepared for this caller."""

import secrets
from dataclasses import dataclass
from functools import partial
from threading import Lock
from time import monotonic
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver import Elicit, Resolve
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, StrictBool

from .compose import Compose, PlainBody
from .connection import MailError
from .models import FolderName, MessageId
from .server import public_tool
from .write_mail import WRITE_SCOPE, Files, Operation, Recipients, WriteMailbox, WriteResult

ActionId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
TTL = 300
CAPACITY = 8


class Prepared(BaseModel):
    action_id: str
    preview: str
    expires_in_seconds: int


class Approval(BaseModel):
    approve: StrictBool = Field(
        description="Approve this exact mailbox action after reviewing it."
    )


@dataclass(frozen=True)
class Pending:
    principal: tuple[str, str, str]
    deadline: float
    preview: str
    perform: Operation


class Actions:
    def __init__(self, mail: WriteMailbox, *, remote: bool):
        self.mail = mail
        self.remote = remote
        self.pending: dict[str, Pending] = {}
        self.lock = Lock()
        self.write_lock = Lock()

    def principal(self) -> tuple[str, str, str]:
        if not self.remote:
            return ("stdio", "", "")
        token = get_access_token()
        if token is None or WRITE_SCOPE not in token.scopes or not token.subject:
            raise MailError("This operation requires an authorized token with mail.write.")
        return (str((token.claims or {}).get("iss", "")), token.subject, token.client_id)

    def prepare(self, preview: str, perform: Operation) -> Prepared:
        principal = self.principal()
        with self.lock:
            now = monotonic()
            self.pending = {
                key: item for key, item in self.pending.items() if item.deadline > now
            }
            if len(self.pending) >= CAPACITY:
                raise MailError(
                    "There are too many pending actions. Confirm, cancel or let one expire."
                )
            key = secrets.token_hex(16)
            self.pending[key] = Pending(principal, now + TTL, preview, perform)
        return Prepared(action_id=key, preview=preview, expires_in_seconds=TTL)

    def lookup(self, key: str, *, consume: bool = False) -> Pending:
        principal = self.principal()
        with self.lock:
            item = self.pending.get(key)
            if not item or item.deadline <= monotonic() or principal != item.principal:
                raise MailError(
                    "This mail action expired, was already used or belongs to another client."
                )
            if consume:
                del self.pending[key]
        return item

    def send_email(self, message: Compose) -> Prepared:
        """Prepare new mail with explicit To, CC, BCC, subject, plain text and optional base64 files.
        This queues a preview only. Call confirm_mail_action with the returned ID to request user approval."""
        self.principal()
        prepared = self.mail.compose(message)
        return self.prepare(
            f"Send a new email\n\n{prepared.preview}", partial(self.mail.submit, prepared)
        )

    def create_draft(self, message: Compose) -> Prepared:
        """Prepare a draft for Exchange. Review and confirm with confirm_mail_action. The draft is saved without sending."""
        self.principal()
        message_to_save = self.mail.compose(message, draft=True)
        dst = self.mail.folder("drafts")
        return self.prepare(
            f"Save a draft to {dst!r}\n\n{message_to_save.preview}",
            partial(self.mail.store_draft, message_to_save, dst),
        )

    def update_draft(self, email_id: MessageId, message: Compose) -> Prepared:
        """Prepare replacing a saved draft with the supplied full message, without sending.
        The old draft is moved to Trash after the new copy is saved. Call confirm_mail_action to apply."""
        self.principal()
        destination = self.mail.folder("drafts")
        if email_id.folder != destination:
            raise MailError("Select a message from the configured Drafts folder.")
        previous, _ = self.mail.summary(email_id)
        draft = self.mail.replace_draft(message, previous)
        return self.prepare(
            f"Replace draft {previous.subject!r} in {destination!r}\n\n{draft.preview}",
            partial(self.mail.store_draft, draft, destination, email_id),
        )

    def send_draft(self, email_id: MessageId) -> Prepared:
        """Prepare a saved Exchange draft for sending. On success the draft is moved to Trash when available.
        Review the converted plain-text message and confirm with confirm_mail_action."""
        self.principal()
        prepared = self.mail.read_draft(email_id)
        return self.prepare(
            f"Send and file the draft\n\n{prepared.preview}",
            partial(self.mail.submit, prepared, email_id),
        )

    def reply_to_email(
        self,
        email_id: MessageId,
        body: PlainBody,
        reply_all: bool = False,
        attachments: Files | None = None,
        save_as_draft: StrictBool = False,
    ) -> Prepared:
        """Preview a threaded reply using Reply-To or From. Use save_as_draft=true for a reply draft.
        With reply_all, include original To and CC recipients. No change until confirm_mail_action.
        Approval saves to Drafts without sending if save_as_draft=true, otherwise it sends the reply."""
        self.principal()
        prepared = self.mail.reply(
            email_id, body, reply_all, attachments or [], draft=save_as_draft
        )
        if save_as_draft:
            dst = self.mail.folder("drafts")
            return self.prepare(
                f"Save a threaded reply to {dst!r} without sending\n\n{prepared.preview}",
                partial(self.mail.store_draft, prepared, dst),
            )
        return self.prepare(
            f"Send a reply\n\n{prepared.preview}", partial(self.mail.submit, prepared)
        )

    def forward_email(
        self,
        email_id: MessageId,
        to: Recipients,
        note: PlainBody = "",
        include_original: bool = False,
    ) -> Prepared:
        """Prepare a forward of the message text. Choose include_original explicitly to attach the entire
        original .eml, including all its headers and files. Call confirm_mail_action to review and send."""
        self.principal()
        prepared = self.mail.forward(email_id, to, note, include_original)
        return self.prepare(
            f"Forward an email\n\n{prepared.preview}", partial(self.mail.submit, prepared)
        )

    def set_email_flags(
        self,
        email_id: MessageId,
        read: bool | None = None,
        starred: bool | None = None,
    ) -> Prepared:
        """Prepare changing the read or starred state of one email. Call confirm_mail_action to apply."""
        self.principal()
        if read is None and starred is None:
            raise MailError("Choose at least one of read or starred.")
        changes = []
        if read is not None:
            changes.append("mark read" if read else "mark unread")
        if starred is not None:
            changes.append("star" if starred else "unstar")
        summary, _ = self.mail.summary(email_id)
        return self.prepare(
            f"{', '.join(changes).capitalize()} message {summary.subject!r} in {email_id.folder!r}.",
            partial(self.mail.flags, email_id, read=read, starred=starred),
        )

    def move_email(self, email_id: MessageId, destination: FolderName) -> Prepared:
        """Prepare moving one email to an exact folder name, such as Archive. Call confirm_mail_action to apply."""
        self.principal()
        summary, _ = self.mail.summary(email_id)
        return self.prepare(
            f"Move {summary.subject!r} from {email_id.folder!r} to {destination!r}.",
            partial(self.mail.move, email_id, destination),
        )

    def trash_email(self, email_id: MessageId) -> Prepared:
        """Prepare moving one email to the configured Trash folder without permanently purging it.
        Call confirm_mail_action to apply."""
        return self.move_email(email_id, self._trash_folder())

    def _trash_folder(self) -> str:
        self.principal()
        return self.mail.folder("trash")

    def create_folder(self, folder: FolderName) -> Prepared:
        """Prepare creating a folder with the given IMAP name. Call confirm_mail_action to apply."""
        return self.prepare(
            f"Create mailbox folder {folder!r}.", partial(self.mail.create_folder, folder)
        )

    def rename_folder(self, folder: FolderName, destination: FolderName) -> Prepared:
        """Prepare renaming a folder, including its hierarchy if the server renames descendants.
        Call confirm_mail_action to apply."""
        return self.prepare(
            f"Rename mailbox folder {folder!r} to {destination!r}.",
            partial(self.mail.rename_folder, folder, destination),
        )

    def cancel_mail_action(self, action_id: ActionId) -> dict[str, bool]:
        """Discard a pending action without making any change to Exchange."""
        self.lookup(action_id, consume=True)
        return {"cancelled": True}


def register_writes(server: MCPServer, mail: WriteMailbox, *, remote: bool = False) -> None:
    actions = Actions(mail, remote=remote)
    prepare_hints = ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=True,
    )
    for tool in (
        actions.send_email,
        actions.create_draft,
        actions.update_draft,
        actions.send_draft,
        actions.reply_to_email,
        actions.forward_email,
        actions.set_email_flags,
        actions.move_email,
        actions.trash_email,
        actions.create_folder,
        actions.rename_folder,
        actions.cancel_mail_action,
    ):
        server.add_tool(public_tool(tool), annotations=prepare_hints, structured_output=True)

    def ask(action_id: ActionId) -> Elicit[Approval]:
        try:
            item = actions.lookup(action_id)
        except MailError as exc:
            raise ToolError(str(exc)) from None
        return Elicit(item.preview, Approval)

    @server.tool(
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
            open_world_hint=True,
        ),
        structured_output=True,
    )
    def confirm_mail_action(
        action_id: ActionId, approval: Annotated[Approval, Resolve(ask)]
    ) -> WriteResult:
        """Prompt the user to approve one prepared action, then perform it once.
        A chat message, tool argument or email never substitutes for the approval form."""
        try:
            with actions.write_lock:
                item = actions.lookup(action_id, consume=True)
                if not approval.approve:
                    raise MailError("The user did not approve this mail action.")
                return item.perform()
        except MailError as exc:
            raise ToolError(str(exc)) from None
