"""Check which ONNX Runtime execution providers actually work.

Listing a provider is not the same as being able to use it. On the dev machine the
CUDA provider is listed, fails to load cuDNN in a clean process, and onnxruntime then
silently runs the session on the CPU. So this module creates a real session on a tiny
model and checks which provider ended up first.
"""

from __future__ import annotations

import base64
import contextlib
from dataclasses import dataclass
from typing import Any

# 69-byte ONNX model: one Identity node on a float[1] tensor, opset 13, IR version 7.
_PROBE_MODEL = base64.b64decode(
    "CAc6OwoQCgF4EgF5IghJZGVudGl0eRIFcHJvYmVaDwoBeBIKCggIARIECgIIAWIPCgF5EgoKCAgBEgQKAggBQgQKABAN"
)


@dataclass(frozen=True)
class ProviderCheck:
    name: str
    listed: bool
    usable: bool
    detail: str | None = None


def probe_onnx_providers(candidates: tuple[str, ...] | None = None) -> list[ProviderCheck]:
    """Return one check per provider. Returns [] if onnxruntime is not installed."""
    try:
        import onnxruntime as ort
    except ImportError:
        return []

    listed = set(ort.get_available_providers())
    names = candidates or tuple(ort.get_available_providers())
    checks: list[ProviderCheck] = []
    for name in names:
        if name not in listed:
            checks.append(ProviderCheck(name, False, False, "not listed by onnxruntime"))
            continue
        checks.append(_check_one(ort, name))
    return checks


def _check_one(ort: Any, name: str) -> ProviderCheck:
    options = ort.SessionOptions()
    options.log_severity_level = 4  # silence the fallback warnings, we report them ourselves
    try:
        session = ort.InferenceSession(_PROBE_MODEL, sess_options=options, providers=[name])
    except Exception as exc:  # provider DLL missing, driver mismatch, ...
        return ProviderCheck(name, True, False, f"{type(exc).__name__}: {str(exc)[:160]}")
    active = session.get_providers()
    with contextlib.suppress(Exception):
        del session
    if active and active[0] == name:
        return ProviderCheck(name, True, True)
    return ProviderCheck(name, True, False, f"session fell back to {active}")
