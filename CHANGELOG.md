# Changelog

## 0.2.0

- Added opt-in send, draft, reply, forward, flags, folder moves, Trash, folder creation and folder renaming.
- Added user approval tied to each prepared action and a separate OAuth scope for remote writes.
- Verified STARTTLS submission, BCC handling and rejection paths against a loopback SMTP server. Live SMTP delivery remains unverified.

## 0.1.0 candidate

- Added ten read-only mailbox tools with UID-based paging, header-linked threads, selective MIME reads and bounded file retrieval.
- Added local stdio and single-owner OAuth-protected Streamable HTTP.
- Added Windows, macOS, Linux and container setup instructions, offline protocol tests and CI.

The official Python client is covered by tests. MCP Inspector 2.17 verified stdio discovery. Docker Compose served OAuth discovery and rejected an unauthenticated MCP request. University Exchange, external identity providers and vendor AI clients still need authorized end-to-end validation.
