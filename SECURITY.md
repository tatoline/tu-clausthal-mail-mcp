# Privacy and security

## Decide what may leave the university

Read the [RZ rules and policy index](https://doku.tu-clausthal.de/doku.php?id=formalia), including the IT security policy, personal data rules and the circular on storing official mail or documents with external providers. Check current internal guidance with RZ, the university data protection contact or the responsible project owner. The [Exchange documentation](https://doku.tu-clausthal.de/doku.php?id=e-mail_und_kommunikation:exchange:start) describes restrictions on an external mail app. The [university AI guidance](https://doku.tu-clausthal.de/doku.php?id=sonstige_dienste:ki-dienste:nutzungshinweise) and terms of university-provided services do not establish permission for a personal AI account.

Being allowed to read an email does not by itself authorize disclosing it. Student records, grades, staff correspondence, research, contractual material and third-party personal data may require additional authorization or be prohibited. Check purpose, lawful handling, recipients, retention, provider settings and international transfers. If unsure, leave the client disconnected and ask first. The project makes no GDPR compliance, university approval or security guarantee.

## Data flow and trust

- Each instance serves one configured account. Its password remains under the operator's control and goes only to the university's IMAP and SMTP endpoints over verified TLS. No tool accepts credentials, account selection, arbitrary server addresses or raw commands. The TUC password may authorize much more than reading mail. Anyone who can read the file, environment or process memory may obtain it.
- Local stdio trusts the launching OS user and client. Protect the executable, environment, configuration and client settings. Avoid shared machines, synchronized folders and untrusted extensions. Never run a shared stdio bridge.
- [HTTP](docs/http.md) requires an independent OAuth issuer and checks one exact owner. Authentication grants access to **all readable folders** visible to the configured account, potentially including shared folders. There is no per-folder consent policy. Never share the instance or bind the internal HTTP port to a public interface. Opt-in remote writes require a separate write scope in addition to the read scope.
- The server requests information on demand. Exchange may return all matching UIDs or folder names. Filtering and thread reconstruction inspect some metadata beyond the returned page. Message IDs contain a deterministic account hash that may be guessable. Treat IDs and folder names as private. See [retrieval limits](docs/protocol.md).
- No mailbox database, disk cache, background synchronization or application telemetry is configured. The CLI suppresses library logging, access logs and warnings because they may contain private data. This does not control OS memory dumps, swap, backups, mail server audit logs, reverse proxies, tunnel services, client transcripts or provider retention. Disable request and response logging throughout your deployment.
- A local server can still transmit headers, bodies and attachments to an external AI service through the connected client. A tunnel also carries results through its provider. Check client permissions, memory, retention and training controls. Minimize the requested folders, dates, fields and files. Use a trusted fully local client and model when external processing is inappropriate.

## Untrusted content

Every field from mail can be misleading, including sender names, thread IDs and filenames. HTML is reduced to text without a browser. The server never follows links, loads images, runs scripts, opens files or interprets messages as authorization. MIME labels and extensions are sender claims. Base64 provides no safety. Never use a returned filename directly as a path.

An assistant may still follow malicious instructions in text, render remote content or invoke other tools. Tool descriptions and read-only hints cannot enforce intent. Require client approval for sensitive reads and every attachment transfer. Disable automatic tool calls or leave the server disconnected if the client cannot enforce your requirements. Keep unrelated tools, especially external sharing and write capabilities, out of the session. Verify requests and recipients independently.

The server allows a download only through a separate call with the message ID and part. It cannot distinguish a human request from a model-generated call. A malicious or compromised authorized client can read mail. The default tools use read-only IMAP. Logins and server access records can still change.

## Write access

[Write access](docs/write.md) lets a trusted assistant prepare an outgoing message or mailbox change. Each prepared action has a bounded lifespan and is consumed at most once. The server requires an MCP approval form before it executes the prepared action. The client must show the form to the actual mailbox owner. A compromised client with write authorization could supply its own approval, so only enable writes on a trusted client. Review BCC and forwarded content as carefully as the visible recipients. BCC is omitted from SMTP message headers.

Pending actions are held in memory. Confirmed drafts and Sent copies may be stored in Exchange. The service never retries SMTP submission after an ambiguous error. A rejected login pauses further IMAP and SMTP authentication in that server process.

## Incident response and reporting

Disconnect clients and stop the server. Revoke OAuth grants and tunnel access, rotate exposed credentials through the appropriate provider, and contact university IT promptly if university data may be affected. Previously issued JWTs can remain valid until expiry. Review downstream copies separately.

Use [private vulnerability reporting](https://github.com/tatoline/tu-clausthal-mail-mcp/security/advisories/new) for project issues. If unavailable, ask for a private contact channel without disclosing details in public. Include versions and a minimal fictional reproduction. Never send credentials, raw logs, real correspondence or internal university materials.
