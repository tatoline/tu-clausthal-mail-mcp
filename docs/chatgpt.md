# ChatGPT custom connections

Reviewed 4 December 2026 against OpenAI's [custom MCP guide](https://developers.openai.com/api/docs/guides/custom-mcp-server), [plan and workspace guidance](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt), [plugin authentication guide](https://developers.openai.com/plugins/build/auth) and [Secure MCP Tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels). This project has no verified end-to-end ChatGPT connection. Check the current UI, issuer compatibility and university authorization before investing in a deployment.

## Eligibility

- OpenAI documents full custom MCP support on ChatGPT web for Business and Enterprise/Edu. Business creation and publication are restricted to admins and owners. Enterprise/Edu admins and owners can grant creation and testing through role-based permissions and control publication. Never publish access to a personal mailbox across a workspace.
- The Help Center documents read/fetch access for Pro. Availability of individual tools and the chosen tunnel depends on the account and workspace. For sending and mailbox changes, verify eligibility for write-enabled custom MCP servers and support for the approval form. Free, Go and Plus eligibility for this setup is unconfirmed. A student account alone does not confer workspace privileges.
- In the current Plugins flow a separate Developer Mode toggle is unnecessary. Accept the per-server warning only after reviewing the risks. Older Apps or developer interfaces can differ. If the option is missing, check account and workspace policy. A Platform API key alone does not grant ChatGPT permissions.

## Choose the network path

A local stdio command works for desktop MCP clients. ChatGPT web cannot launch that command directly. Configure the [OAuth-protected HTTP server](http.md) for either path below. ChatGPT must be able to discover the resource, complete consent and obtain an owner-bound access token with the exact required audience and scope. Configure the current ChatGPT redirect URI at the issuer. OpenAI documents pre-registered client credentials, client ID metadata documents or dynamic registration where supported. Static OAuth client credentials are distinct from a mailbox password. Use refresh grants if needed.

**Direct HTTPS.** Make the canonical HTTPS resource and discovery endpoint reachable by ChatGPT through a secured proxy. Choose the server URL option and enter the full `/mcp` URL.

**Private Secure MCP Tunnel.** Avoid an inbound public mail endpoint. The tunnel client polls OpenAI over outbound HTTPS and forwards requests locally. Responses, including requested mail, travel through OpenAI. The runtime key authenticates the tunnel process. The mail server still requires OAuth on every MCP request. Do not bridge the local stdio command to a tunnel.

1. In [Platform settings](https://platform.openai.com/settings/organization), create a tunnel and associate the intended Platform organization and ChatGPT workspace. Creation needs Tunnels Read and Manage. Operating and selecting it need Read and Use. Limit access to the intended operator.
2. Install the official [tunnel-client](https://github.com/openai/tunnel-client/releases/latest) on the trusted host. Supply a restricted runtime API key through `CONTROL_PLANE_API_KEY` using a private process environment. Keep it separate from university credentials and chat.
3. Use `tunnel-client help quickstart` to confirm your version's HTTP profile syntax. Configure the private HTTPS URL, matching the resource identity, and the tunnel ID. An illustrative invocation in a POSIX shell follows. Set `TUNNEL_ID` locally first. Replace the example issuer origin with your exact trusted origin. The [tunnel configuration reference](https://github.com/openai/tunnel-client/blob/master/docs/configuration.md) requires explicitly trusting separate OAuth metadata origins. Review the sample profile and limit it to the intended service.

```sh
export MCP_OAUTH_TRUSTED_ORIGINS=https://identity.example.org
tunnel-client init --sample sample_mcp_with_dcr --profile tuc-mail --tunnel-id "$TUNNEL_ID" --mcp-server-url https://mail.example.org/mcp
tunnel-client doctor --profile tuc-mail --explain
tunnel-client run --profile tuc-mail
```

4. Keep the process running. Restrict its local admin interface. The [tunnel onboarding guide](https://github.com/openai/tunnel-client/blob/master/docs/onboarding.md) describes discovery URL rewriting. The authorization server and browser consent flow need separate reachability. Verify resource URL and audience handling with your actual client. If they do not match, stop and resolve the deployment. Keep all token checks enabled.
5. Choose **Tunnel** in ChatGPT and select the associated tunnel. If absent, check workspace association and Tunnels Use permission.

## Connect privately

In ChatGPT web open Plugins, select the plus button and **Add custom MCP server**. Choose the connection above and **OAuth**. Anonymous and mixed discovery modes are unsuitable. Review the risk warning, create the private plugin, complete consent and inspect the tool list. Require approval for sensitive reads. Try `check_connection` before requesting any mail. The [write workflow](write.md) requires a client that presents the approval form. ChatGPT write confirmation with this project remains unverified. Stop if approval controls or data handling are inadequate. Dedicated deep research or indexing features may require other interfaces. This server supplies no indexing service.

A private custom plugin, an administrator-published workspace plugin and a public directory listing have separate distribution rules. Publishing this source repository creates none of them. OpenAI documents a stable public HTTPS endpoint and a separate submission and review process for public distribution. Secure MCP Tunnel does not support public submission. This single-owner service is unsuitable for a shared public endpoint.
