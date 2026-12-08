"""Command line entry point. Keep stdout clean for stdio and never print raw diagnostics."""

import argparse
import logging
import sys
import warnings
from pathlib import Path

import uvicorn
from pydantic import TypeAdapter

from .config import Settings, environment
from .connection import MailError
from .http import HTTPSettings, http_app
from .mail import Mailbox
from .server import local_server
from .write_mail import WriteMailbox, WriteSettings
from .write_tools import register_writes


def main() -> int:
    parser = argparse.ArgumentParser(description="Independent TU Clausthal mail MCP server")
    parser.add_argument("mode", choices=["stdio", "check", "http"], default="stdio", nargs="?")
    parser.add_argument(
        "--env-file",
        type=Path,
        help="Explicit private dotenv file. Environment variables take precedence.",
    )
    parser.add_argument(
        "--container",
        action="store_true",
        help="Bind HTTP inside an isolated container. Publish only on loopback.",
    )
    args = parser.parse_args()
    # SDK, protocol and parser diagnostics may contain complete payloads.
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")
    try:
        values = environment(args.env_file)
        mail = Mailbox(Settings.model_validate(values))
        if args.mode == "check":
            mail.check_connection()
            print("Authenticated over verified TLS.")
        elif args.mode == "http":
            settings = HTTPSettings.model_validate(values)
            writes = None
            if settings.enable_writes:
                if not TypeAdapter(bool).validate_python(
                    values.get("TUC_ENABLE_WRITES", False)
                ):
                    raise MailError("Set TUC_ENABLE_WRITES=true to enable remote writes.")
                writes = WriteMailbox(mail, WriteSettings.model_validate(values))
            uvicorn.run(
                http_app(mail, settings, writes=writes),
                host="0.0.0.0" if args.container else "127.0.0.1",
                port=settings.port,
                access_log=False,
                log_config=None,
                proxy_headers=False,
                limit_concurrency=16,
            )
        else:
            server = local_server(mail)
            if TypeAdapter(bool).validate_python(values.get("TUC_ENABLE_WRITES", False)):
                register_writes(
                    server, WriteMailbox(mail, WriteSettings.model_validate(values))
                )
            server.run()
    except MailError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (ValueError, OSError):
        print(
            "Check your private configuration file, TUC credentials and required transport settings.",
            file=sys.stderr,
        )
        return 2
    except Exception:
        print(
            "Server failed. Check configuration, dependencies and the listening port.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
