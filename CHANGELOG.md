# Changelog

## Unreleased

- Added `save_as_draft` to `reply_to_email` for threaded replies and reply-all drafts. Editing a reply draft preserves its parent and thread history.

## 0.2.0

- Added opt-in send, draft, reply, forward, flags, folder moves, Trash, folder creation and folder renaming.
- Added user approval tied to each prepared action and a separate OAuth scope for remote writes.
- Verified STARTTLS submission, BCC handling and rejection paths against a loopback SMTP server. Live SMTP delivery remains unverified.

## 0.1.0 candidate (historical)

- Added ten read-only mailbox tools with UID-based paging, header-linked threads, selective MIME reads and bounded file retrieval.
- Added local stdio and single-owner OAuth-protected Streamable HTTP.
- Added Windows, macOS, Linux and container setup instructions, offline protocol tests and CI.

At this milestone, MCP Inspector 2.17 verified discovery of the read-only tools, and Docker Compose served OAuth discovery and rejected an unauthenticated MCP request.
