# Connect an MCP client

Review [privacy](../SECURITY.md) and run the [local login check](../README.md) first. The examples use the executable installed by uv. The MCP client starts and stops the server. No port, tunnel or OAuth service is needed for stdio.

## Codex

Run this from the checkout after the [local setup](../README.md#install-locally). Use the same private file you used for the login check.

### Windows PowerShell

```powershell
$server = (Resolve-Path .venv\Scripts\tuc-mail.exe).Path
$config = Join-Path $env:LOCALAPPDATA 'tuc-mail\mail.env'
codex mcp add tuc_mail -- "$server" stdio --env-file "$config"
codex mcp get tuc_mail
```

### macOS and Linux

```sh
server="$(pwd)/.venv/bin/tuc-mail"
config="$HOME/.config/tuc-mail/mail.env"
codex mcp add tuc_mail -- "$server" stdio --env-file "$config"
codex mcp get tuc_mail
```

Open a new Codex chat and ask it to call `check_connection` using `tuc_mail`. Restart the app if the tools are missing. Enable [writes](write.md) in the private file if you want to send mail or change the mailbox. Review each action in the approval form before it runs. The Codex launch command has been checked with live IMAP authentication. The approval flow is covered by automated MCP tests. See [Codex MCP documentation](https://developers.openai.com/codex/mcp).

## Claude Desktop

These are manual configuration examples for versions that support local MCP servers. No desktop extension bundle is distributed. Check [Anthropic's local setup guide](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop) and your administrator's policy. Local tools may be limited to specific desktop modes, including local Cowork. Verify tool availability in the intended mode before relying on it.

1. Open the local MCP configuration in Desktop settings, under Developer or the Desktop app extensions controls depending on version. The usual file is `%APPDATA%\Claude\claude_desktop_config.json` on Windows or `~/Library/Application Support/Claude/claude_desktop_config.json` on macOS.
2. Merge the `tuc-mail` entry into the existing `mcpServers` object. Replace both paths with your own absolute paths. Keep existing entries and keep credentials out of this JSON.
3. Quit completely and reopen Claude Desktop. Check local MCP status and review the tool permissions. Start with `check_connection`. Require approval for reads and downloads. Do not connect if the client's permissions or data handling are unsuitable.

### Windows

Run `(Resolve-Path .venv\Scripts\tuc-mail.exe).Path` in the checkout to find the command. JSON requires doubled backslashes.

```json
{
  "mcpServers": {
    "tuc-mail": {
      "command": "C:\\Users\\Student\\tu-clausthal-mail-mcp\\.venv\\Scripts\\tuc-mail.exe",
      "args": ["stdio", "--env-file", "C:\\Users\\Student\\AppData\\Local\\tuc-mail\\mail.env"]
    }
  }
}
```

### macOS

```json
{
  "mcpServers": {
    "tuc-mail": {
      "command": "/Users/student/tu-clausthal-mail-mcp/.venv/bin/tuc-mail",
      "args": ["stdio", "--env-file", "/Users/student/.config/tuc-mail/mail.env"]
    }
  }
}
```

## Other clients, including Linux

For any trusted stdio client, use the executable and argument array above with the appropriate path, typically `/home/student/...` on Linux. In a terminal, stdio waits silently for protocol input. Use `check` for an interactive login test. Do not enable a client feature that automatically relays local stdio to other users.

For [mailbox changes](write.md), use a client that presents MCP form elicitation to the user. For an OAuth-capable Streamable HTTP client, follow the [HTTP guide](http.md) and supply the canonical HTTPS URL ending in `/mcp`. The server has no legacy SSE-only endpoint. The official SDK client is tested on both transports. MCP Inspector 2.17 verified the default read-only tool list over stdio. The approval flow for vendor clients has not been verified end to end.

[Claude remote connectors](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) originate from Anthropic's cloud even in Desktop. A loopback URL alone cannot work. Anthropic lists individual and managed plans, with a one-connector limit on Free and organization controls on managed plans. Check current eligibility and OAuth compatibility. Avoid workspace-wide access to a personal instance.
