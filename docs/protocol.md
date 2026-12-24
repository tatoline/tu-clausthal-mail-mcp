# Protocol choices and limits

Documentation reviewed on 4 December 2026. University configuration and client eligibility can change.

## University settings

The [student overview](https://www.rz.tu-clausthal.de/en/for-students/cloud-communication) describes migration from CommuniGate Pro. The [general groupware page](https://www.rz.tu-clausthal.de/en/our-services/system-services/e-mail-and-groupware) still mentions the older system. This project follows the more specific [Exchange guide](https://doku.tu-clausthal.de/doku.php?id=e-mail_und_kommunikation:exchange:start) and [RZ Thunderbird settings](https://doku.tu-clausthal.de/doku.php?id=e-mail_und_kommunikation:exchange:mozilla-thunderbird:start).

| Setting | Documented value |
| --- | --- |
| Incoming | `exchange.tu-clausthal.de`, IMAP 993, implicit SSL/TLS |
| Outgoing | Same host, submission 587 with verified STARTTLS for opt-in sending. |
| Login | `tu-clausthal\TUC-User` and normal TUC password |

The host and port are fixed to avoid sending university credentials to a configurable destination. Python checks the certificate chain against trusted CAs and verifies the hostname, with a TLS 1.2 minimum. The RZ publishes certificate information. No static fingerprint is pinned. No client certificate requirement or universal off-campus VPN requirement was established from the mail setup guide. Off-campus access and account-specific restrictions remain untested. Consult [RZ VPN guidance](https://doku.tu-clausthal.de/doku.php?id=netzwerk_und_internet:vpn:virtual_private_network:start) and support if needed.

The guide specifies password authentication without promising individual IMAP capabilities. The client uses SASL PLAIN when advertised, otherwise permitted IMAP LOGIN with an ASCII password. It never retries a rejected login with another mechanism. A non-ASCII password needs PLAIN. Socket operations time out after 15 seconds each. A rejected login pauses authentication in that process until restart. Live IMAP login was confirmed on one account. Automated tests use fictional mail only. SMTP uses an advertised PLAIN or LOGIN authentication method after STARTTLS, and live SMTP delivery remains unverified. No Graph, Microsoft 365, OAuth mail login, webmail scraping or legacy host fallback is assumed.

## MCP and transport choices

The [current specification](https://modelcontextprotocol.io/specification/2026-07-28) and [official Python SDK](https://github.com/modelcontextprotocol/python-sdk) support the required transports. The locked SDK 2.3 provides typed tools, validation, OAuth resource discovery and client tests. The separate [FastMCP framework](https://gofastmcp.com/docs/getting-started/welcome) is unnecessary for this small tool set. The HTTP adapter verifies access tokens. The mail service knows nothing about MCP or OAuth. There is no separate synchronization service.

## Retrieval semantics

- `list_folders` pages the server list with `offset` and `limit` (default 100, maximum 200). Use returned selectable names, including localized Sent, Drafts and Archive if present. IMAPClient handles modified UTF-7. Folder status uses STATUS.
- A message `id` is an object containing an account tag, exact folder, UIDVALIDITY and UID. Pass the whole object as `email_id`. It is distinct from the sender's Message-ID header. Moving or renaming mail or resetting UIDVALIDITY can invalidate it. An ID grants no access by itself.
- Searches combine filters with AND. `recipient` matches To or CC. `keywords` is one IMAP TEXT substring across headers and body as indexed by Exchange. Matching, international text support and indexing depend on the server. Text travels as IMAP literals. Dates are inclusive YYYY-MM-DD delivery days using IMAP INTERNALDATE, independent of the displayed Date header. Missing or invalid dates return null. A timestamp without a known offset stays naive.
- Recent means highest folder UID first, so imported or moved mail can appear first. Pages default to 10 and allow 1–25. Repeat the same filters with the returned `before` object until null. Results can change between calls. A search may receive the entire matching UID list. Narrow very broad searches. Attachment filtering checks up to 100 MIME structures per page and can produce an empty page with a continuation.
- Read-only selection uses EXAMINE. Header and part reads use bounded BODY.PEEK sections. Search returns selected headers and flags, never attachment bytes. Up to 16 KiB of selected headers are parsed per message. Check `headers_truncated`. `read_email` prefers plain text, falls back to HTML text and returns up to 256 KiB of encoded body input across parts. If Exchange returns NIL for a requested text section, `read_email` returns the other available text with `truncated=true`. If all requested text sections return NIL, the read fails. Missing metadata, malformed MIME or unknown encodings may yield partial text or a safe error. Encrypted content is not decrypted.
- Threads scan relationship headers on the newest 100 messages per requested folder plus the seed. Add up to two exact `additional_folders`, for example Sent. Exact angle-bracket IDs in Message-ID, In-Reply-To and References connect messages in either direction, including siblings. Only matches need full summary headers. The seed comes first, followed by linked messages, up to 25. Older, missing or forged headers can cause omissions or false links. Check `scanned` and `truncated`. No subject fallback is used.
- File metadata includes inline images and unsupported parts. For PDFs, search with `has_attachments=true`, then inspect `list_attachments` for `application/pdf`. Use `get_attachment` only for an explicitly requested `part`. PDF, plain text, CSV, PNG and JPEG are eligible by declared MIME type. Limits are 1,500,000 encoded bytes and 1 MiB decoded. `downloadable` is a preliminary size, type and encoding check. Malformed or oversized data can still fail. No automatic file saving, antivirus check or text extraction is provided. Clients may reject or truncate base64 well below these limits.
- Results are structured MCP output. Some SDK clients wrap list results in a `result` field or also expose a text representation. Client context limits apply.
