import re
import tomllib
from pathlib import Path

import pytest
from pydantic import ValidationError

from oculyx.core.config import OculyxConfig, is_loopback, load_config


def test_defaults_bind_to_loopback_without_token():
    cfg = OculyxConfig()
    assert cfg.api.host == "127.0.0.1"
    assert cfg.api.access_token is None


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


@pytest.mark.parametrize("token", ["tk_x\r\ny", "tk x", "clé", "tk\0x"])
def test_a_token_that_cannot_be_sent_is_refused(token):
    with pytest.raises(ValidationError, match="plain letters") as e:
        OculyxConfig(alerts={"token": token})
    assert token not in str(e.value.errors(include_input=False))


def test_a_copied_line_break_after_a_token_does_no_harm():
    assert OculyxConfig(alerts={"token": "tk_x\r\n"}).alerts.token.get_secret_value() == "tk_x"


@pytest.mark.parametrize("host", ["127.0.0.1", "127.5.5.5", "::1", "localhost"])
def test_loopback_hosts(host):
    assert is_loopback(host)


def test_unknown_keys_are_rejected(tmp_path):
    path = tmp_path / "oculyx.toml"
    path.write_text("[api]\ntelemetry = true\n")
    with pytest.raises(ValidationError):
        load_config(path)


def test_environment_overrides_the_file_and_keeps_secrets_out_of_repr(tmp_path):
    path = tmp_path / "oculyx.toml"
    path.write_text("[api]\nport = 9000\n[storage]\nretention_days = 7\n")
    env = {"OCULYX_API_HOST": "0.0.0.0", "OCULYX_API_ACCESS_TOKEN": "y" * 30, "OCULYX_CAMERA_FPS": "5"}  # noqa: S104
    cfg = load_config(path, env)
    assert (cfg.api.host, cfg.api.port, cfg.camera.fps, cfg.storage.retention_days) == (
        "0.0.0.0",  # noqa: S104
        9000,
        5.0,
        7,
    )
    assert "y" * 30 not in repr(cfg)


def test_a_settings_file_in_the_working_directory_is_used(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert load_config(env={}) == OculyxConfig()
    (tmp_path / "oculyx.toml").write_text("[detector]\ndevice = 'cpu'\n")
    assert load_config(env={}).detector.device == "cpu"


@pytest.mark.parametrize(
    "section",
    [
        {"alerts": {"push": "ntfy"}},  # nowhere to send to
        {"alerts": {"push": "ntfy", "url": "ftp://example.lan/x"}},
        {"alerts": {"push": "ntfy", "url": "https://ntfy.sh/"}},  # no topic
        {"alerts": {"push": "ntfy", "url": "https://ntfy.sh/family"}},  # guessable
        {"alerts": {"push": "webhook", "url": "http://example.com/hook"}},  # readable on the way
        {"alerts": {"remind_after_s": [300, 60]}},
        {"vision": {"confirm_from": 0.3, "reject_below": 0.6}},
        {"camera": {"fps": 0}},
    ],
)
def test_contradictory_settings_are_rejected(section):
    with pytest.raises(ValidationError):
        OculyxConfig(**section)


@pytest.mark.parametrize(
    "alerts",
    [
        {"push": "ntfy", "url": "https://ntfy.sh/kitchen-8f3a91c07b2d"},
        {"push": "ntfy", "url": "https://ntfy.example.com/family", "token": "tk_x"},
        {"push": "webhook", "url": "http://192.168.1.20:8123/api/webhook/x"},
        {"push": "webhook", "url": "http://homeassistant.local:8123/x"},
    ],
)
def test_usable_alert_addresses(alerts):
    assert OculyxConfig(alerts=alerts).alerts.push == alerts["push"]


def test_load_from_toml(tmp_path):
    path = tmp_path / "oculyx.toml"
    path.write_text("[storage]\nretention_days = 7\n")
    assert load_config(path).storage.retention_days == 7


def test_the_user_guide_shows_every_setting_with_its_default():
    guide = (Path(__file__).parents[3] / "docs" / "USER_GUIDE.md").read_text(encoding="utf-8")
    example = re.search(r"<!-- settings: .*?-->\n```toml\n(.*?)```", guide, re.DOTALL)[1]
    assert OculyxConfig.model_validate(tomllib.loads(example)) == OculyxConfig()
    for name, section in OculyxConfig.model_fields.items():
        part = example.split(f"[{name}]\n")[1].split("\n[")[0]
        for setting in section.annotation.model_fields:
            assert re.search(rf"^(# )?{setting} = ", part, re.MULTILINE), f"{name}.{setting} is not explained"
