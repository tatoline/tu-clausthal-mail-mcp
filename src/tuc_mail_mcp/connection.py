"""One verified TLS connection per operation. Never reuse selected mailbox state."""

import ssl
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from threading import Lock

from imapclient import IMAPClient
from imapclient.exceptions import LoginError

from .config import Settings

HOST = "exchange.tu-clausthal.de"


def tls_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


class MailError(Exception):
    """Only fixed, safe messages may cross the tool boundary."""


class Connections:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._login_lock = Lock()
        self._blocked = False

    @contextmanager
    def login_attempt(self) -> Iterator[None]:
        with self._login_lock:
            if self._blocked:
                raise MailError("Login paused. Check credentials and restart the server.")
            yield

    def pause_login(self) -> None:
        self._blocked = True

    def _authenticate(self, client: IMAPClient) -> None:
        with self.login_attempt():
            username = self.settings.login
            password = self.settings.password.get_secret_value()
            try:
                if client.has_capability("AUTH=PLAIN"):
                    client.plain_login(username, password)
                elif client.has_capability("LOGINDISABLED") or not password.isascii():
                    raise MailError("No compatible password login method is available.")
                else:
                    # imaplib quotes the password only. Escape the domain separator.
                    client.login('"' + username.replace("\\", "\\\\") + '"', password)
            except LoginError:
                self.pause_login()
                raise MailError(
                    "Login failed. Check your TUC account and restart the server."
                ) from None

    @contextmanager
    def open(self) -> Iterator[IMAPClient]:
        try:
            client = IMAPClient(
                HOST, port=993, ssl=True, ssl_context=tls_context(), timeout=15, use_uid=True
            )
            try:
                self._authenticate(client)
                yield client
                # A lost logout response does not reverse a successful operation.
                with suppress(Exception):
                    client.logout()
            finally:
                with suppress(Exception):
                    client.shutdown()
        except MailError:
            raise
        except ssl.SSLCertVerificationError:
            raise MailError(
                "Mail certificate verification failed. Check the clock and trusted CAs."
            ) from None
        except (OSError, EOFError):
            raise MailError(
                "Mail connection failed or timed out. Check network access."
            ) from None
        except Exception:
            raise MailError(
                "Mailbox request failed. Check the folder, filters or message ID."
            ) from None
