import asyncio
import socket
import time
from unittest.mock import patch

import httpx2
import jwt
import pytest
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import ValidationError
from starlette.testclient import TestClient

from tuc_mail_mcp.config import Settings
from tuc_mail_mcp.http import HTTPSettings, http_app
from tuc_mail_mcp.mail import Mailbox

CONFIG = dict(
    MCP_RESOURCE="https://mail.example.org/mcp",
    MCP_ISSUER="https://id.example.org",
    MCP_JWKS_URL="https://id.example.org/keys",
    MCP_OWNER_SUB="owner",
)


@pytest.fixture
def auth():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())

    def sign(typ="at+jwt", **changes):
        claims = dict(
            iss=CONFIG["MCP_ISSUER"],
            aud=CONFIG["MCP_RESOURCE"],
            sub="owner",
            client_id="demo",
            iat=now,
            exp=now + 120,
            scope="mail.read",
        )
        claims.update(changes)
        return jwt.encode(claims, key, algorithm="RS256", headers={"typ": typ, "kid": "test"})

    with patch(
        "jwt.PyJWKClient.fetch_data",
        return_value={
            "keys": [
                dict(
                    jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True),
                    kid="test",
                )
            ]
        },
    ):
        yield sign


def app(port=8000):
    box = Mailbox(Settings(TUC_USERNAME="fiction", TUC_PASSWORD="sample-only"))
    return http_app(box, HTTPSettings.model_validate(dict(CONFIG, MCP_PORT=port)))


def test_requires_https():
    with pytest.raises(ValidationError):
        HTTPSettings.model_validate(dict(CONFIG, MCP_JWKS_URL="http://id.example.org/keys"))


def test_protected_routes(auth):
    with TestClient(app(), base_url="https://mail.example.org") as client:
        metadata = client.get("/.well-known/oauth-protected-resource/mcp").json()
        assert metadata["resource"] == CONFIG["MCP_RESOURCE"]
        assert metadata["authorization_servers"] == [CONFIG["MCP_ISSUER"]]
        for method in ["GET", "POST", "DELETE"]:
            result = client.request(method, "/mcp")
            assert (
                result.status_code == 401
                and "resource_metadata" in result.headers["www-authenticate"]
            )
        for token in [
            "invalid",
            auth(sub="another"),
            auth(aud="elsewhere"),
            auth(exp=1),
            auth(iss="wrong"),
            auth(typ="JWT"),
            auth() + "bad",
        ]:
            assert (
                client.post("/mcp", headers={"Authorization": "Bearer " + token}).status_code
                == 401
            )
        assert (
            client.post(
                "/mcp", headers={"Authorization": "Bearer " + auth(scope="other")}
            ).status_code
            == 403
        )
        for name, value in [("Origin", "https://other.example"), ("Host", "other.example")]:
            result = client.post(
                "/mcp", json={}, headers={"Authorization": "Bearer " + auth(), name: value}
            )
            assert result.status_code in {403, 421}


def test_http_client(auth):
    async def run():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            server = uvicorn.Server(
                uvicorn.Config(app(port), log_config=None, access_log=False)
            )
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(15):
                    while not server.started:
                        await asyncio.sleep(0.01)
                    async with httpx2.AsyncClient(
                        headers={"Authorization": "Bearer " + auth()}, trust_env=False
                    ) as http:
                        async with streamable_http_client(
                            f"http://127.0.0.1:{port}/mcp", http_client=http
                        ) as streams:
                            async with ClientSession(streams[0], streams[1]) as session:
                                await session.initialize()
                                assert len((await session.list_tools()).tools) == 10
                                with patch("tuc_mail_mcp.connection.IMAPClient"):
                                    result = await session.call_tool("check_connection", {})
                                    assert result.structured_content == {"connected": True}
            finally:
                server.should_exit = True
                await task

    asyncio.run(run())
