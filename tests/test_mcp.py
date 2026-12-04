import asyncio
import sys
from unittest.mock import patch

from imapclient.exceptions import LoginError
from mcp import Client, StdioServerParameters

from tuc_mail_mcp.config import Settings
from tuc_mail_mcp.mail import Mailbox
from tuc_mail_mcp.server import local_server

TOOLS = {
    "check_connection",
    "list_folders",
    "get_mailbox_status",
    "search_emails",
    "list_recent_emails",
    "get_unread_emails",
    "read_email",
    "get_email_thread",
    "list_attachments",
    "get_attachment",
}


def test_stdio_discovery():
    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "tuc_mail_mcp", "stdio"],
            env={"TUC_USERNAME": "fiction", "TUC_PASSWORD": "sample-only"},
        )
        async with Client(params) as client:
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == TOOLS
            for tool in tools:
                assert tool.annotations.read_only_hint and not tool.annotations.destructive_hint
                assert tool.output_schema and "password" not in str(tool.input_schema).lower()

    asyncio.run(run())


def test_tool_errors():
    async def run():
        server = local_server(
            Mailbox(Settings(TUC_USERNAME="fiction", TUC_PASSWORD="private-example"))
        )
        with patch("tuc_mail_mcp.connection.IMAPClient") as factory:
            factory.return_value.plain_login.side_effect = LoginError("private-example")
            async with Client(server) as client:
                for args in [
                    {"limit": 26},
                    {"folder": "bad\r\nname"},
                    {"sender": "bad\x00name"},
                ]:
                    assert (await client.call_tool("search_emails", args)).is_error
                factory.assert_not_called()
                result = await client.call_tool("check_connection", {})
                assert (
                    result.is_error
                    and "private-example" not in str(result)
                    and "Login failed" in str(result)
                )

    asyncio.run(run())


def test_missing_config_fails_closed(monkeypatch, capsys):
    from tuc_mail_mcp.__main__ import main

    monkeypatch.setattr(sys, "argv", ["tuc-mail", "http"])
    monkeypatch.setenv("TUC_PASSWORD", "private-example")
    monkeypatch.delenv("MCP_OWNER_SUB", raising=False)
    monkeypatch.setenv("TUC_USERNAME", "fiction")
    with (
        patch("tuc_mail_mcp.__main__.uvicorn.run") as serve,
        patch("logging.disable"),
        patch("warnings.simplefilter"),
    ):
        assert main() == 2
        serve.assert_not_called()
    assert "private-example" not in capsys.readouterr().err
