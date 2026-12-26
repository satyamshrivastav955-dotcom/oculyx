"""Settings with safe defaults.

Settings come from a TOML file (`oculyx.toml` in the working directory, or `--config`), then from
environment variables named `OCULYX_<SECTION>_<KEY>`, which is how a container receives its secrets.
Unknown keys are errors, so a misspelt setting cannot be silently ignored.

Network exposure is opt-in: the API binds to loopback unless told otherwise, and any non-loopback bind
requires an access token. There is no telemetry setting because there is no telemetry.
"""

from __future__ import annotations

import ipaddress
import os
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl, SecretStr, model_validator

MIN_TOKEN_LENGTH = 24
MIN_OPEN_TOPIC = 16  # an ntfy topic without a token is protected only by being hard to guess
DEFAULT_FILE = Path("oculyx.toml")
ENV_PREFIX = "OCULYX_"


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def is_home_network(host: str) -> bool:
    """Whether a name or address belongs to this computer or a private network."""
    try:
        return ipaddress.ip_address(host.strip("[]")).is_private
    except ValueError:
        return "." not in host or host.endswith((".local", ".lan", ".internal", ".home.arpa"))


def _sendable(token: SecretStr) -> SecretStr:
    """Copying often adds a space or a line break at the end. Anything else unusual could not be sent, and
    the error about that would show the token in the log."""
    text = token.get_secret_value().strip()
    if not text.isascii() or not text.isprintable() or " " in text:
        raise ValueError("a token may contain only plain letters, digits and symbols")
    return SecretStr(text)


Token = Annotated[SecretStr, AfterValidator(_sendable)]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ApiConfig(_Section):
    host: str = "127.0.0.1"
    port: int = Field(8780, ge=1, le=65535)
    access_token: Token | None = None

    @model_validator(mode="after")
    def _require_token_when_exposed(self) -> Self:
        if is_loopback(self.host):
            return self
        token = self.access_token.get_secret_value() if self.access_token else ""
        if len(token) < MIN_TOKEN_LENGTH:
            raise ValueError(
                f"api.host={self.host!r} exposes Oculyx to the network. "
                f"Set api.access_token to a random string of at least {MIN_TOKEN_LENGTH} "
                "characters, or bind to 127.0.0.1."
            )
        return self


class StorageConfig(_Section):
    data_dir: Path = Path("data")
    models_dir: Path | None = None  # default: "models" inside data_dir
    retention_days: int = Field(30, ge=1)

    @property
    def models(self) -> Path:
        return self.models_dir or self.data_dir / "models"


class CameraConfig(_Section):
    source: str | None = None  # watched as soon as `oculyx serve` starts
    fps: float = Field(10.0, gt=0, le=30)  # frames analysed per second
    max_side: int = Field(640, ge=320, le=1920)  # longest side of the analysed picture


class DetectorConfig(_Section):
    size: Literal["nano", "small", "medium", "pose"] = "nano"
    threshold: float = Field(0.15, gt=0, lt=1)
    device: Literal["auto", "cuda", "cpu"] = "auto"


class VisionConfig(_Section):
    """The vision model that checks each possible fall."""

    enabled: bool = True
    precision: Literal["nf4", "bf16"] = "nf4"
    frames: int = Field(16, ge=2, le=32)  # shown per check; chosen with the two limits in BENCHMARKS.md
    describe: bool = True
    # The model's probability that it saw a fall. In between, the fall is unconfirmed but still alerted.
    confirm_from: float = Field(0.7, ge=0, le=1)
    reject_below: float = Field(0.3, ge=0, le=1)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.reject_below > self.confirm_from:
            raise ValueError("vision.reject_below must not be above vision.confirm_from")
        return self

    def judge(self, probability: float | None) -> Literal["confirmed", "unconfirmed", "rejected"]:
        """What the model's probability means. Only a rejection silences a fall, so no answer is not one."""
        if probability is None:
            return "unconfirmed"
        if probability >= self.confirm_from:
            return "confirmed"
        return "rejected" if probability < self.reject_below else "unconfirmed"


class AlertsConfig(_Section):
    """Who is told about a fall, and when. Alerts always appear on the dashboard; `push` adds a phone."""

    push: Literal["off", "ntfy", "webhook"] = "off"
    url: HttpUrl | None = None
    token: Token | None = None
    send_picture: bool = False  # a picture of someone's home leaves this computer only if this is set
    dashboard_url: HttpUrl | None = None  # adds a link to the incident
    wait_for_verdict_s: float = Field(15.0, ge=0, le=300)
    remind_after_s: tuple[float, ...] = (60.0, 300.0)  # while the person is still down

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if self.push != "off":
            if self.url is None or not self.url.host:
                raise ValueError(f"alerts.push = {self.push!r} needs alerts.url")
            if self.url.scheme != "https" and not is_home_network(self.url.host):
                raise ValueError("alerts.url must start with https:// unless it is on your own network")
            topic = (self.url.path or "").strip("/")
            if self.push == "ntfy" and not topic:
                raise ValueError("alerts.url needs a topic, for example https://ntfy.sh/<long random name>")
            if self.push == "ntfy" and self.token is None and len(topic) < MIN_OPEN_TOPIC:
                raise ValueError(
                    "anyone who guesses an ntfy topic can read it: use at least "
                    f"{MIN_OPEN_TOPIC} random characters, or set alerts.token"
                )
        if list(self.remind_after_s) != sorted(self.remind_after_s):
            raise ValueError("alerts.remind_after_s must be in increasing order")
        return self


class OculyxConfig(_Section):
    api: ApiConfig = ApiConfig()
    storage: StorageConfig = StorageConfig()
    camera: CameraConfig = CameraConfig()
    detector: DetectorConfig = DetectorConfig()
    vision: VisionConfig = VisionConfig()
    alerts: AlertsConfig = AlertsConfig()


def _from_environment(env: Mapping[str, str]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for section, info in OculyxConfig.model_fields.items():
        fields = getattr(info.annotation, "model_fields", {})
        for key in fields:
            value = env.get(f"{ENV_PREFIX}{section}_{key}".upper())
            if value:
                out.setdefault(section, {})[key] = value
    return out


def load_config(path: Path | None = None, env: Mapping[str, str] | None = None) -> OculyxConfig:
    """`path`, or `oculyx.toml` here if there is one, or the defaults; environment variables win."""
    if path is None and DEFAULT_FILE.is_file():
        path = DEFAULT_FILE
    values: dict[str, Any] = {}
    if path is not None:
        with path.open("rb") as fh:
            values = tomllib.load(fh)
    for section, overrides in _from_environment(os.environ if env is None else env).items():
        values[section] = {**values.get(section, {}), **overrides}
    return OculyxConfig.model_validate(values)
