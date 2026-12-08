# Docker

Use a current Linux-container Docker engine with Compose v2. Follow the [README](../README.md) to create the private file. Docker operators can read mounted secrets. Use a trusted machine. The build context excludes private files and the image runs without root privileges.

Build from the repository root.

```sh
docker build -t tuc-mail:0.2.0 .
```

## Local stdio and login check

On Linux and macOS, set `config` to the absolute private file path. Run as the file owner so a mode-600 file stays private. Use a non-root account.

```sh
config="$HOME/.config/tuc-mail/mail.env"
docker run --rm -i --read-only --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$config,dst=/run/mail.env,readonly" \
  tuc-mail:0.2.0 check --env-file /run/mail.env
```

On Windows with Docker Desktop and PowerShell, allow access to the specific file if prompted.

```powershell
$config = Join-Path $env:LOCALAPPDATA 'tuc-mail\mail.env'
docker run --rm -i --read-only --mount "type=bind,src=$config,dst=/run/mail.env,readonly" tuc-mail:0.2.0 check --env-file /run/mail.env
```

For a local MCP client use `docker` as the executable, pass the same arguments separately and replace `check` with `stdio`. Expand paths and numeric IDs first. Keep `-i` and omit a TTY. No ports are required. The Docker `--read-only` switch applies to the container filesystem. To enable sending and mailbox changes, configure [write access](write.md) in the mounted file.

## OAuth HTTP with Compose

Complete the [HTTP configuration](http.md) in the same file. On Linux or macOS set the following environment variables.

```sh
export TUC_CONFIG="$config" TUC_UID="$(id -u)" TUC_GID="$(id -g)"
```

In PowerShell use `$env:TUC_CONFIG = $config`. Compose defaults to UID and GID 65532. If the file cannot be read, check bind permissions and file ownership without making credentials world-readable.

```sh
docker compose up --build
```

Compose fixes port 8000 inside the container and publishes only `127.0.0.1:8000` on the host. Keep the container isolated from untrusted peers. Supply the HTTPS proxy and OAuth issuer separately. Stop with `docker compose down`.
