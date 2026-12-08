# OAuth-protected Streamable HTTP

Use stdio for a local client when possible. This advanced setup requires an authorization server you trust and control or are authorized to use. Each deployment serves exactly one mailbox and accepts one OAuth subject. Never point a shared connector at it.

## Configure the issuer

1. Register a dedicated HTTPS resource such as `https://mail.example.org/mcp` with a single audience equal to that exact URL. Use a domain you control. For a private tunnel this may be an internal HTTPS identity that the tunnel can reach.
2. Configure authorization code with PKCE, consent, exact client redirect URIs and the `mail.read` scope. Restrict grants to your identity and trusted clients. Get the redirect URI and registration method from your client. Publish authorization server or OpenID discovery and HTTPS signing keys. Do not use university credentials as OAuth client credentials.
3. Issue short-lived **access tokens** signed with RS256 and a key ID. Require the `at+jwt` or `application/at+jwt` type, a single string `aud`, exact `iss` and `sub`, numeric `iat` and `exp`, `client_id` and a space-separated `scope` containing `mail.read`. Time claims are validated, including `nbf` when present. An ID token, opaque token, shared API key or a generic JWT without the access-token type will fail. Verify this profile with your issuer before deployment. Configure refresh tokens if your client requires them.
4. Obtain your immutable subject from the issuer's administration interface for this resource. Never substitute a display name. Use the exact issuer string including any trailing slash. The public JWKS URL must belong to your trusted issuer's signing infrastructure.

Add these settings alongside the TUC credentials in the private file. Replace all examples.

```dotenv
MCP_RESOURCE=https://mail.example.org/mcp
MCP_ISSUER=https://identity.example.org/
MCP_JWKS_URL=https://identity.example.org/.well-known/jwks.json
MCP_OWNER_SUB=replace-with-your-issuer-subject
MCP_PORT=8000
```

From the checkout, using the `config` variable in the README, start the service.

```sh
uv run --no-sync tuc-mail http --env-file "$config"
```

## Optional remote writes

Follow the [write setup](write.md) to set `TUC_ENABLE_WRITES` and configure the mailbox address. Also set `MCP_ENABLE_WRITES=true` for this endpoint. Add `mail.write` to your OAuth client grant and token scope alongside `mail.read`. Write-enabled HTTP endpoints require both scopes for MCP requests. Read-only endpoints keep the existing scope. The server verifies the token subject and binds prepared actions to the OAuth client ID.

The client needs form elicitation over MCP 2026-07-28 or later for this stateless HTTP endpoint. Test approval and cancellation before relying on writes in a vendor client. Proxy request limits must allow up to 3 MiB if you send attachments.

## Network boundary

The internal service listens on `127.0.0.1:8000` by default and speaks cleartext HTTP only on that private hop. Use a trusted same-host TLS reverse proxy with a valid certificate for the canonical resource. Forward `/mcp` and `/.well-known/oauth-protected-resource/mcp` to loopback. Preserve the canonical Host, Authorization and MCP headers, including protocol version. Disable proxy body/header logging, caching and buffering. Apply rate limits, request size limits and timeouts. Never forward the plain HTTP port directly to the internet. The `--container` switch is only for an isolated container with loopback-only host publishing.

The SDK serves public resource discovery metadata and requires OAuth for the MCP endpoint, including discovery of tools. Stateless requests are checked independently. Accepted Host values are the canonical authority and the configured local loopback names with port. If Origin is supplied it must match the canonical HTTPS origin. Browser clients needing cross-origin access or clients lacking protected resource discovery may be incompatible.

Check both routes before linking a client. Substitute your own hostname. The first request should return public resource metadata and the second HTTP 401 with a `WWW-Authenticate` challenge.

```sh
curl -i https://mail.example.org/.well-known/oauth-protected-resource/mcp
curl -i https://mail.example.org/mcp
```

Complete consent in the client. Check tool discovery, then call `check_connection`. Stop if another user can access tools. The server verifies signatures using cached issuer public keys and validates tokens locally. It does not introspect revocation on every call. Stop the service immediately if access must end before token expiry.

The test suite covers discovery, signed tokens, owner isolation, scope and origin checks, authenticated SDK requests, and write approval and replay protection. Live issuer setup, reverse proxy deployment and vendor consent flows are operator-specific and unverified. See the [MCP authorization specification](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization).
