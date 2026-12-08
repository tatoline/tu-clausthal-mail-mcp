# Contributing

Use a descriptive branch name. Keep changes small, include fictional regression tests and update the relevant guide.

```sh
uv sync --locked --python 3.13
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
uv build
```

CI runs offline mailbox tests on Windows, macOS and Linux. The protocol test launches an actual SDK client and server subprocess, a loopback IMAP fixture and a temporary test CA. The HTTP tests use ephemeral signing keys. Never put real accounts, certificates, message exports or private logs into fixtures or issues. Follow [private security reporting](SECURITY.md).

Live checks are manual and opt-in. First establish that local access and any proposed external processing are permitted. Use the README login check, then a trusted local client with fictional messages in an authorized mailbox. Compare unread flags before and after reads in a separate mail client with automatic marking disabled. Keep live checks out of CI and avoid sharing results containing personal information.

Before a release, review the diff, build and install the wheel in a clean environment, exercise MCP discovery, run the checks above, review dependency advisories and scan tracked files and full Git history for secrets. Verify documentation against actual client tests. Record unverified services and limitations.

Keep default installations read-only. Write tools require explicit opt-in, a separate OAuth scope for remote access, user approval, and tests for both successful and rejected operations.
