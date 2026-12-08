"""Single-owner OAuth resource server. An external authorization server handles consent."""

from urllib.parse import urlsplit

import anyio
import jwt
from mcp.server import MCPServer
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, field_validator
from starlette.applications import Starlette

from .compose import MAX_WIRE_BYTES
from .mail import Mailbox
from .server import INSTRUCTIONS, register
from .write_mail import WRITE_SCOPE, WriteMailbox
from .write_tools import register_writes

SCOPE = "mail.read"


class HTTPSettings(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True, url_preserve_empty_path=True)
    issuer: AnyHttpUrl = Field(alias="MCP_ISSUER")
    resource: AnyHttpUrl = Field(alias="MCP_RESOURCE")
    jwks: AnyHttpUrl = Field(alias="MCP_JWKS_URL")
    owner: str = Field(alias="MCP_OWNER_SUB", min_length=1, repr=False)
    port: int = Field(default=8000, alias="MCP_PORT", ge=1, le=65535)
    enable_writes: bool = Field(default=False, alias="MCP_ENABLE_WRITES")

    @field_validator("issuer", "resource", "jwks")
    @classmethod
    def https(cls, url: AnyHttpUrl) -> AnyHttpUrl:
        if url.scheme != "https" or url.username or url.password or url.query or url.fragment:
            raise ValueError("Use a plain HTTPS URL.")
        return url

    @field_validator("resource")
    @classmethod
    def endpoint(cls, url: AnyHttpUrl) -> AnyHttpUrl:
        if url.path != "/mcp":
            raise ValueError("Resource path must be /mcp.")
        return url


class OwnerVerifier:
    def __init__(self, settings: HTTPSettings):
        self.settings = settings
        self.keys = jwt.PyJWKClient(str(settings.jwks), timeout=5)

    def verify(self, token: str) -> AccessToken | None:
        header = jwt.get_unverified_header(token)
        if (
            header.get("typ", "").lower() not in {"at+jwt", "application/at+jwt"}
            or header.get("alg") != "RS256"
        ):
            return None
        key = self.keys.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            issuer=str(self.settings.issuer),
            audience=str(self.settings.resource),
            subject=self.settings.owner,
            options={
                "require": ["exp", "iat", "sub", "iss", "aud", "client_id", "scope"],
                "strict_aud": True,
            },
        )
        if not isinstance(claims["client_id"], str) or not claims["client_id"]:
            return None
        return AccessToken(
            token=token,
            client_id=claims["client_id"],
            subject=claims["sub"],
            scopes=claims["scope"].split(),
            expires_at=claims["exp"],
            resource=claims["aud"],
            claims={"iss": claims["iss"]},
        )

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            return await anyio.to_thread.run_sync(self.verify, token)
        except Exception:
            # Malformed claims, invalid signatures and unavailable keys all fail closed.
            return None


def http_app(
    mail: Mailbox,
    settings: HTTPSettings,
    *,
    writes: WriteMailbox | None = None,
) -> Starlette:
    if settings.enable_writes != (writes is not None):
        raise ValueError("HTTP write configuration is incomplete.")
    auth = AuthSettings(
        issuer_url=settings.issuer,
        resource_server_url=settings.resource,
        validate_token_resource=True,
        required_scopes=[SCOPE, WRITE_SCOPE] if writes else [SCOPE],
    )
    server = register(
        MCPServer(
            "TU Clausthal Mail (independent)",
            instructions=INSTRUCTIONS,
            auth=auth,
            token_verifier=OwnerVerifier(settings),
        ),
        mail,
    )
    if writes is not None:
        register_writes(server, writes, remote=True)
    host = urlsplit(str(settings.resource)).netloc
    security = TransportSecuritySettings(
        allowed_hosts=[host, f"127.0.0.1:{settings.port}", f"localhost:{settings.port}"],
        allowed_origins=[f"https://{host}"],
    )
    return server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        max_request_body_size=MAX_WIRE_BYTES if writes else 65536,
        transport_security=security,
    )
