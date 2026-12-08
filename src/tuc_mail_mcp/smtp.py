"""Submit a single message through the university's authenticated SMTP service."""

import base64
import smtplib
from contextlib import suppress

from .compose import Outgoing
from .connection import HOST, Connections, MailError, tls_context


class Submission:
    def __init__(self, connections: Connections):
        self.connections = connections

    def authenticate(self, smtp: smtplib.SMTP) -> None:
        settings = self.connections.settings
        with self.connections.login_attempt():
            smtp.user, smtp.password = settings.login, settings.password.get_secret_value()
            try:
                methods = smtp.esmtp_features.get("auth", "").upper().split()
                if "PLAIN" in methods:
                    credential = f"\0{smtp.user}\0{smtp.password}".encode()
                    code, response = smtp.docmd(
                        "AUTH", "PLAIN " + base64.b64encode(credential).decode("ascii")
                    )
                    if code == 334:
                        code, response = smtp.docmd(
                            base64.b64encode(credential).decode("ascii")
                        )
                    if code != 235:
                        raise smtplib.SMTPAuthenticationError(code, response)
                elif "LOGIN" in methods and smtp.password.isascii():
                    smtp.auth("LOGIN", smtp.auth_login, initial_response_ok=False)
                else:
                    raise MailError("SMTP offers no compatible authentication method.")
            except smtplib.SMTPAuthenticationError:
                self.connections.pause_login()
                raise MailError(
                    "SMTP login rejected. Check your TUC account and restart the server."
                ) from None
            finally:
                smtp.user = smtp.password = ""

    def send(self, message: Outgoing) -> None:
        smtp: smtplib.SMTP | None = None
        transferring = False
        try:
            smtp = smtplib.SMTP(HOST, 587, timeout=15)
            if smtp.ehlo()[0] != 250:
                raise MailError("SMTP submission is unavailable.")
            smtp.starttls(context=tls_context())
            if smtp.ehlo()[0] != 250:
                raise MailError("SMTP did not accept negotiation after TLS.")
            self.authenticate(smtp)
            if smtp.mail(message.sender)[0] != 250:
                raise MailError("SMTP rejected the configured sender. Check TUC_EMAIL.")
            for position, address in enumerate(message.recipients, start=1):
                if smtp.rcpt(address)[0] not in {250, 251, 252}:
                    raise MailError(
                        f"SMTP rejected recipient {position}. The message was not submitted."
                    )
            transferring = True
            if smtp.data(message.wire)[0] != 250:
                raise MailError(
                    "SMTP rejected the message. Check the recipient, size and mail policy."
                )
        except MailError:
            raise
        except smtplib.SMTPDataError:
            raise MailError(
                "SMTP rejected the message. Check the recipient, size and mail policy."
            ) from None
        except (OSError, smtplib.SMTPException):
            if transferring:
                raise MailError(
                    "SMTP did not confirm delivery. Check Sent and the recipient before trying again."
                ) from None
            raise MailError(
                "SMTP connection or TLS negotiation failed before submission."
            ) from None
        finally:
            if smtp is not None:
                with suppress(OSError):
                    smtp.close()
