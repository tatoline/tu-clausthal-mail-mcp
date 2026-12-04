import ssl
from unittest.mock import patch

import pytest
from imapclient.exceptions import LoginError
from pydantic import ValidationError

from tuc_mail_mcp.config import Settings, environment
from tuc_mail_mcp.connection import Connections, MailError


def settings():
    return Settings(TUC_USERNAME="example", TUC_PASSWORD="fictional-only")


def test_private_file(tmp_path, monkeypatch):
    monkeypatch.delenv("TUC_PASSWORD", raising=False)
    monkeypatch.setenv("TUC_USERNAME", "example")
    path = tmp_path / "config"
    path.write_text("TUC_PASSWORD='Straße $test # test'\n", encoding="utf8")
    config = Settings.model_validate(environment(path))
    assert config.login == r"tu-clausthal\example"
    assert config.password.get_secret_value() == "Straße $test # test"
    assert "Straße" not in repr(config)


@pytest.mark.parametrize(
    ("user", "password"), [("", "p"), ("a\nb", "p"), ("a", ""), ("a", "a\rb")]
)
def test_invalid_config(user, password):
    with pytest.raises(ValidationError):
        Settings(TUC_USERNAME=user, TUC_PASSWORD=password)


@patch("tuc_mail_mcp.connection.IMAPClient")
def test_tls_and_cleanup(factory):
    client = factory.return_value
    client.has_capability.return_value = False
    with Connections(settings()).open():
        pass
    options = factory.call_args.kwargs
    assert options["ssl"] and options["port"] == 993 and options["timeout"] == 15
    assert options["ssl_context"].check_hostname
    assert options["ssl_context"].verify_mode == ssl.CERT_REQUIRED
    client.login.assert_called_once_with(r'"tu-clausthal\\example"', "fictional-only")
    client.logout.assert_called_once()


@patch("tuc_mail_mcp.connection.IMAPClient")
def test_login_stops_and_redacts(factory):
    client = factory.return_value
    client.plain_login.side_effect = LoginError("fictional-only")
    connections = Connections(settings())
    for message in ["Login failed", "Login paused"]:
        with pytest.raises(MailError, match=message) as error, connections.open():
            pytest.fail("unexpected login")
        assert "fictional-only" not in str(error.value)
    client.plain_login.assert_called_once()
    client.login.assert_not_called()
    assert client.shutdown.call_count == 2


@patch("tuc_mail_mcp.connection.IMAPClient")
def test_interruption(factory):
    with pytest.raises(MailError, match="timed out"), Connections(settings()).open():
        raise TimeoutError("private details")
    factory.return_value.shutdown.assert_called_once()


@patch("tuc_mail_mcp.connection.IMAPClient")
def test_certificate_failure_stops_before_login(factory):
    factory.side_effect = ssl.SSLCertVerificationError("private details")
    with (
        pytest.raises(MailError, match="certificate verification failed"),
        Connections(settings()).open(),
    ):
        pytest.fail("unexpected connection")
    factory.assert_called_once()


@patch("tuc_mail_mcp.connection.IMAPClient")
def test_login_disabled_without_plain(factory):
    client = factory.return_value
    client.has_capability.side_effect = lambda capability: capability == "LOGINDISABLED"
    with pytest.raises(MailError, match="No compatible"), Connections(settings()).open():
        pytest.fail("unexpected login")
    client.login.assert_not_called()
    client.plain_login.assert_not_called()
