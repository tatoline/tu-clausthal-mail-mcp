# Sending mail and managing your mailbox

Write tools are opt-in. The server uses the same TUC account for all reads and writes. You can compose plain-text mail, save and replace drafts, send drafts, reply or reply-all, forward, change read and starred flags, move mail, use Trash, and create or rename folders.

## Enable writes locally

Add the following to the private configuration file you already use with `--env-file`. Set the write flag to enable mailbox organization. To compose or send mail, also replace the example address with the primary address of that TUC mailbox.

```dotenv
TUC_ENABLE_WRITES=true
TUC_EMAIL=firstname.lastname@tu-clausthal.de
```

Keep the documented short `TUC_USERNAME` and `TUC_PASSWORD` for authentication. The [RZ mail setup](https://doku.tu-clausthal.de/doku.php?id=e-mail_und_kommunikation:exchange:mozilla-thunderbird:start) treats the login ID and email address as separate settings. The server fixes the From header and envelope sender to `TUC_EMAIL`. Individual tool calls cannot override them.

Restart your MCP client or reconnect the server. Call `list_folders` to find your mailbox's exact folder names. The server uses Exchange's special-use flags for Drafts, Sent, and Trash when available. Set `TUC_DRAFTS_FOLDER`, `TUC_SENT_FOLDER` or `TUC_TRASH_FOLDER` in the same file if Exchange does not tag the correct folder. Preserve spaces and accents in folder names.

For [remote HTTP](http.md), also set `MCP_ENABLE_WRITES=true` and configure the OAuth grant with both `mail.read` and `mail.write`. A read-only deployment stays usable with `mail.read`.

## Review and confirm

Every write tool prepares an action and returns its preview and action ID. `confirm_mail_action` asks the MCP client to show the preview and collect your explicit approval through an MCP form. Check the recipients, including BCC, the body, attachments and folder before approving. An action expires after five minutes and runs at most once per ID. The client must support MCP form elicitation and surface it to you. You can also discard a pending action with `cancel_mail_action`.

If a client cannot display the confirmation form, the write does not go through. Use only a trusted client that presents the approval form to a person. See [privacy and security](../SECURITY.md) before granting a cloud client access.

| Tool | Prepares |
| --- | --- |
| `send_email` | A new plain-text message with To, CC, BCC and optional files |
| `create_draft` | A new draft in Exchange. Recipients can be added later. |
| `update_draft` | A full replacement for a stored draft. The prior copy goes to Trash after the save. |
| `send_draft` | A stored draft converted to plain text, with supported attachments. After submission, the draft goes to Trash if available. |
| `reply_to_email` | A threaded reply using Reply-To or From, with optional reply-all and files. Set `save_as_draft=true` to save it in Drafts on approval. |
| `forward_email` | A text forward. Set `include_original` to attach the entire original `.eml` with its headers and files. |
| `set_email_flags` | Mark one message read, unread, starred or unstarred |
| `move_email` | Move one message to a named folder, such as Archive |
| `trash_email` | Move one message to Trash. You can restore it with `move_email`. |
| `create_folder` and `rename_folder` | Create or rename an IMAP folder |

## Reply drafts

Use the original message's `email_id` from search or a folder listing. Call `reply_to_email` with that ID, the new `body` and `save_as_draft=true`. Set `reply_all=true` only if you want to include the original To and CC recipients. Add any new files via `attachments`. The original files are left untouched.

The first call only returns a preview. For a draft, check that it says “Save a threaded reply” and names the Drafts folder. Approving that action with `confirm_mail_action` stores the reply without sending it. The original message's flags stay unchanged. Discard a preview with `cancel_mail_action` to leave the mailbox unchanged.

If you omit `save_as_draft` or set it to `false`, the preview says “Send a reply” and approval **sends** the message. Cancel that action and prepare a new one if you meant to save a draft. A missing or invalid original Message-ID prevents a threaded draft. The server never falls back to sending.

The saved reply carries the original Message-ID in `In-Reply-To` and the thread history in `References`. Both survive `update_draft`. As with any replacement, supply the complete message including the attachments you want to keep. Sending later with `send_draft` requires separate approval.

## Limits and failure handling

Compose accepts up to 25 recipients, 32,000 body characters and five base64 attachments totaling 2 MiB. Files use explicit names and content. The tools do not open local file paths. A complete forward can contain confidential material or addresses in the original headers. Review the original before approving a complete forward.

Submission goes directly to Exchange over verified STARTTLS. `sent` means Exchange accepted the message, which can still bounce later. `sent_copy_saved=false` means the message was accepted but the server could not check or file a Sent copy. If your Exchange deployment files submitted mail automatically, set `TUC_SAVE_SENT=false` to disable MCP filing. `draft_trashed=false` means the original draft may remain. Do not retry a send just because filing failed. If the connection drops during submission, confirm the outcome before retrying.

Moving a message requires IMAP MOVE or UIDPLUS. The latter uses a UID-scoped copy, delete flag and expunge. A failed operation can leave the destination copy in place. Check both folders before retrying. Folder names or message IDs may change after moves or renames. No tool purges Trash or deletes folders.
