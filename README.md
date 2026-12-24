# TU Clausthal Mail MCP

Search and read your TU Clausthal Exchange mailbox from an MCP client. Enable write access to send, reply, forward, work with drafts and organize your mailbox. The server requires confirmation before sending mail or changing your mailbox. Each student runs their own instance. This independent community project has no university affiliation or endorsement.

**Cloud AI and your mailbox.** If you connect this server to ChatGPT, Claude or another cloud AI assistant, retrieved email headers, bodies and attachments can be sent to that provider, even when the MCP server runs on your PC. To keep mailbox data out of cloud AI services, use a local MCP client with a locally running model. Check TU Clausthal policies before using a cloud assistant with university correspondence. See the [privacy and security guide](SECURITY.md).

## What works

The server starts with ten read-only tools. With [write access enabled](docs/write.md), it offers 23 tools in total. There is no background sync, mailbox database, analytics or shared account service.

### Read-only tools

| Tool | Result |
| --- | --- |
| `check_connection` | Successful authentication or a sanitized error |
| `list_folders` | Actual folder names and flags, including custom and localized folders |
| `get_mailbox_status` | Total and unread counts for one folder |
| `search_emails` | Selected headers matching combined filters |
| `list_recent_emails` | Headers in descending mailbox UID order |
| `get_unread_emails` | Unread headers in the same order |
| `read_email` | Headers, text, thread IDs and file metadata |
| `get_email_thread` | Related headers linked by message IDs across selected folders |
| `list_attachments` | MIME parts, filenames, types, inline status and encoded sizes |
| `get_attachment` | One explicitly selected, size-limited file as base64 |

### Opt-in write tools

These tools prepare an action for review. Use `confirm_mail_action` to approve it or `cancel_mail_action` to discard it. See the [write setup and limits](docs/write.md).

| Tool | What it prepares or does |
| --- | --- |
| `send_email` | Prepare a new message with To, CC, BCC and optional attachments |
| `create_draft` | Prepare a new draft in Exchange |
| `update_draft` | Prepare a replacement for a saved draft |
| `send_draft` | Prepare a saved draft for sending |
| `reply_to_email` | Preview a reply or reply-all. Set `save_as_draft=true` to save it in the original thread on approval. |
| `forward_email` | Prepare a text forward or attach the complete original message |
| `set_email_flags` | Prepare marking a message read, unread, starred or unstarred |
| `move_email` | Prepare moving a message to another folder |
| `trash_email` | Prepare moving a message to Trash |
| `create_folder` | Prepare creating a mailbox folder |
| `rename_folder` | Prepare renaming a mailbox folder |
| `confirm_mail_action` | Show the prepared action for approval, then apply it once if approved |
| `cancel_mail_action` | Discard a prepared action |

The official Python MCP client has been tested over stdio and authenticated Streamable HTTP. The write suite uses a loopback SMTP server and checks confirmation, replay, and mailbox behavior. Live IMAP login has been confirmed on one TU account. Live SMTP delivery, ChatGPT, Secure MCP Tunnel, Claude Desktop and a production OAuth provider remain unverified. See [protocol notes and limits](docs/protocol.md).

## Install locally

Install [Git](https://git-scm.com/downloads) and [uv](https://docs.astral.sh/uv/getting-started/installation/). Use a current patched Python 3.12–3.14. The examples ask uv for Python 3.13. Run these commands in PowerShell on Windows or Terminal on macOS or Linux.

```sh
git clone https://github.com/tatoline/tu-clausthal-mail-mcp.git
cd tu-clausthal-mail-mcp
uv sync --locked --no-dev --python 3.13
```

### Windows

Keep the configuration in your private local application data folder. Run the copy step once.

```powershell
$dir = Join-Path $env:LOCALAPPDATA 'tuc-mail'
New-Item -ItemType Directory -Force $dir | Out-Null
$config = Join-Path $dir 'mail.env'
if (!(Test-Path $config)) { Copy-Item .env.example $config }
notepad $config
```

### macOS and Linux

Use a private file under your home directory. Substitute your preferred local text editor for `nano` if needed.

```sh
mkdir -p "$HOME/.config/tuc-mail"
config="$HOME/.config/tuc-mail/mail.env"
(umask 077 && cp -n .env.example "$config")
chmod 600 "$config"
nano "$config"
```

### Enter credentials and check the connection

Set `TUC_USERNAME` to the **short TUC user ID**. The server adds the `tu-clausthal\` prefix. Put the TUC password inside single quotes in `TUC_PASSWORD`. Inside single quotes, write a literal apostrophe as `\'` and a backslash as `\\`. Save as UTF-8. Restrict file access to your OS account and trusted administrators. Keep it out of cloud sync and source control.

Alternatively, supply those two environment variables through a trusted process manager and omit `--env-file`. Environment variables override file values. The server never searches for a dotenv file. Read-only mode needs only the two login fields. Opt in to [write access](docs/write.md) for mailbox changes. Composing and sending also need your primary mailbox address.

After reviewing the [university guidance](docs/protocol.md#university-settings), run this explicit live login check in the same terminal. It reads no messages.

```sh
uv run --no-sync tuc-mail check --env-file "$config"
```

On success you should see `Authenticated over verified TLS.` Never paste a password, token, configuration file or private mail into a chat or issue.

### Update an existing installation

Close the client that runs the server, especially on Windows where a running executable can block an upgrade. From the existing checkout run:

```sh
git pull --ff-only
uv sync --locked --no-dev --python 3.13
```

Keep your existing private configuration file and reopen the client. If you want sending and mailbox changes, follow the [write setup](docs/write.md). For Docker, rebuild the image from the updated checkout.

## Connect a client

- [Codex](docs/clients.md#codex), [Claude Desktop](docs/clients.md#claude-desktop) and other local MCP clients can launch the installed executable over stdio.
- [ChatGPT](docs/chatgpt.md) needs a supported custom connection and OAuth. A private tunnel is an optional network path.
- [Remote Streamable HTTP](docs/http.md) requires your own compatible authorization server, an HTTPS resource identity and one allowed owner.
- [Docker](docs/docker.md) provides an optional container for either transport.

```mermaid
flowchart LR
    A[Local MCP client] -->|stdio| S[Personal MCP server]
    B[Remote MCP client] -->|HTTPS or private tunnel| H[OAuth check]
    H --> S
    S -->|IMAP over verified TLS| E[TU Exchange]
    S -->|SMTP with verified STARTTLS for sending| E
```

The official MCP SDK handles schemas and transports. The mailbox layer uses IMAP for folders, message retrieval and mailbox changes, and SMTP for outgoing messages. Results travel back to the requesting client. Only the HTTP variant needs an external OAuth issuer.

## Example requests

- What unread emails did I receive today?
- Find the latest email from my professor at the address I give you.
- Summarize university emails from this week. Ask before opening sensitive messages.
- Find emails mentioning Simulation Engineering.
- What deadlines are mentioned in my recent emails? Cite each message.
- Show emails containing PDF attachments. Check metadata only.
- Summarize my correspondence with a particular lecturer. Include my Sent folder.

With [write access enabled](docs/write.md), you can ask for actions such as:

- Draft a reply to this email confirming I can attend, then ask me to review it.
- Prepare an email to my project group with the updated meeting time.
- Move the selected message to Archive after I review the action.

Start with narrow date ranges and small result counts. Search uses delivery dates and mailbox order. A thread can be incomplete, and a client may truncate large responses. Verify important dates and decisions in the original mail.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Configuration error | Verify the absolute file path, UTF-8 encoding, short ID and inherited variables. HTTP needs additional settings. |
| Login failed or paused | Stop the client. Verify your account with RZ before restarting. Repeated restarts can lock an account. |
| Timeout or certificate error | Check connectivity, system clock and OS trust store. Ask RZ about current network restrictions. Keep verification enabled. |
| Folder unavailable or stale ID | Run `list_folders` and search again after moves, renames or mailbox resets. |
| Empty search page | Follow `before` if present. Try narrower filters or a simpler phrase if Exchange rejects a search. |
| No tools in a desktop client | Use absolute paths, restart the client and check its local MCP policy. |
| Only the read tools appear | Set `TUC_ENABLE_WRITES=true` in the file the client actually loads and reconnect. For HTTP, enable remote writes and obtain both OAuth scopes. |
| Sending or composing asks for a sender | Set `TUC_EMAIL` to the primary address of the authenticated mailbox. |
| A write cannot be confirmed | Use a client that supports MCP approval forms. Review the [write guide](docs/write.md). |
| HTTP 401 or 403 | Check OAuth discovery, token type, owner, audience, scope and proxy header handling. Never share a token for diagnosis. |

## Development

See [contributing](CONTRIBUTING.md), [security reporting](SECURITY.md) and the [changelog](CHANGELOG.md). The project is distributed under the [MIT License](LICENSE).
