import pytest
from pydantic import ValidationError

from oculyx.core.config import OculyxConfig, is_loopback, load_config


def test_defaults_bind_to_loopback_without_token():
    cfg = OculyxConfig()
    assert cfg.api.host == "127.0.0.1"
    assert cfg.api.access_token is None
    assert cfg.storage.encrypt_at_rest is False


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.20", "::", "example.lan"])  # noqa: S104
def test_network_bind_requires_token(host):
    with pytest.raises(ValidationError, match="access_token"):
        OculyxConfig(api={"host": host})


def test_short_token_is_rejected():
    with pytest.raises(ValidationError):
        OculyxConfig(api={"host": "0.0.0.0", "access_token": "short"})  # noqa: S104


def test_network_bind_with_long_token_is_allowed():
    cfg = OculyxConfig(api={"host": "0.0.0.0", "access_token": "x" * 32})  # noqa: S104
    assert cfg.api.access_token.get_secret_value() == "x" * 32
    assert "x" * 32 not in repr(cfg)  # the token must not leak through repr/logging


@pytest.mark.parametrize("host", ["127.0.0.1", "127.5.5.5", "::1", "localhost"])
def test_loopback_hosts(host):
    assert is_loopback(host)


def test_unknown_keys_are_rejected(tmp_path):
    path = tmp_path / "oculyx.toml"
    path.write_text("[api]\ntelemetry = true\n")
    with pytest.raises(ValidationError):
        load_config(path)


def test_load_from_toml(tmp_path):
    path = tmp_path / "oculyx.toml"
    path.write_text("[storage]\nretention_days = 7\n")
    assert load_config(path).storage.retention_days == 7
