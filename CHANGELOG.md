# Changelog

## 0.1.0 candidate

- Added ten read-only mailbox tools with UID-based paging, header-linked threads, selective MIME reads and bounded file retrieval.
- Added local stdio and single-owner OAuth-protected Streamable HTTP.
- Added Windows, macOS, Linux and container setup instructions, offline protocol tests and CI.

The official Python client is covered by tests. MCP Inspector 2.17 verified stdio discovery. Docker Compose served OAuth discovery and rejected an unauthenticated MCP request. University Exchange, external identity providers and vendor AI clients still need authorized end-to-end validation.
