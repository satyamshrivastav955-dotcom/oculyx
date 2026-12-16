"""Configuration with safe defaults.

Network exposure is opt-in: the API binds to loopback unless told otherwise, and any
non-loopback bind requires an access token. There is no telemetry setting because there
is no telemetry.
"""

from __future__ import annotations

import ipaddress
import tomllib
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

MIN_TOKEN_LENGTH = 24


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class ApiConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: str = "127.0.0.1"
    port: int = Field(8780, ge=1, le=65535)
    access_token: SecretStr | None = None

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


class StorageConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data_dir: Path = Path("data")
    retention_days: int = Field(30, ge=1)
    encrypt_at_rest: bool = False


class OculyxConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api: ApiConfig = ApiConfig()
    storage: StorageConfig = StorageConfig()


def load_config(path: Path | None = None) -> OculyxConfig:
    if path is None:
        return OculyxConfig()
    with path.open("rb") as fh:
        return OculyxConfig.model_validate(tomllib.load(fh))
