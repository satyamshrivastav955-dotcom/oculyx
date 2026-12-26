"""`oculyx doctor`: can this computer run Oculyx, and is anything missing?

Everything is tried rather than looked up: a graphics card that is listed can still be unusable.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from oculyx import core
from oculyx.api.server import STATIC
from oculyx.app.run import write_video
from oculyx.core.config import OculyxConfig
from oculyx.core.hardware import detect_hardware
from oculyx.core.types import Frame
from oculyx.perceive.detectors import RFDetrDetector


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str  # what was found, or how to put it right


def _software() -> Check:
    missing = [m for m in ("torch", "rfdetr") if importlib.util.find_spec(m) is None]
    fix = "run: uv sync --group ml   (or --group ml-cpu without an NVIDIA graphics card)"
    return Check("AI software", not missing, fix if missing else "installed")


def _graphics() -> Check:
    name = "Graphics card"
    try:
        import torch

        right = float((torch.ones(8, device="cuda") * 2).sum()) == 16.0
        return Check(name, right, f"works with PyTorch {torch.__version__}")
    except ImportError:
        return Check(name, False, "cannot be tested without the AI software")
    except Exception as exc:  # no card, wrong driver, a PyTorch without CUDA
        return Check(name, False, f"cannot be used: {str(exc).splitlines()[0][:100]}")


def _detector(cfg: OculyxConfig) -> Check:
    size = cfg.detector.size
    path = cfg.storage.models / "rfdetr" / RFDetrDetector.file(size)
    fix = f"run: uv run oculyx-bench fetch rfdetr/{size} --yes"
    return Check("Person detector", path.is_file(), str(path) if path.is_file() else fix)


def _vision(cfg: OculyxConfig) -> Check:
    if not cfg.vision.enabled:
        return Check("Vision model", False, "turned off in the settings")
    folder = cfg.storage.models / "qwen3-vl-2b-hf"
    found = any(folder.glob("*.safetensors"))
    fix = "run: uv run oculyx-bench fetch Qwen/Qwen3-VL-2B-Instruct/ --yes"
    return Check("Vision model", found, str(folder) if found else fix)


def _dashboard() -> Check:
    built = (STATIC / "index.html").is_file()
    return Check(
        "Dashboard", built, "built" if built else "run in apps/dashboard: npm ci, then npm run build"
    )


def _clips() -> Check:
    frames = [Frame("test", i, i / 10, np.full((48, 64, 3), 40 * i, np.uint8)) for i in range(3)]
    with tempfile.TemporaryDirectory() as folder:
        saved = write_video(Path(folder) / "test.webm", frames)
    return Check("Saving clips", saved, "works" if saved else "this OpenCV cannot write WebM video")


def conclusion(checks: dict[str, bool]) -> tuple[bool, str]:
    """Whether Oculyx can be used at all, and for what."""
    if not (checks["AI software"] and checks["Person detector"]):
        return False, "Not ready yet: see what is missing above."
    if not checks["Graphics card"]:
        return True, "Ready for recorded videos. A live camera is usually too fast without an NVIDIA card."
    if not checks["Vision model"]:
        return True, "Ready to watch a live camera. Without the vision model every fall stays unconfirmed."
    return True, "Ready to watch a live camera and to check falls with the vision model."


def doctor(cfg: OculyxConfig, as_json: bool) -> int:
    pc = detect_hardware()
    checks = [_software(), _graphics(), _detector(cfg), _vision(cfg), _dashboard(), _clips()]
    ready, summary = conclusion({c.name: c.ok for c in checks})
    if as_json:
        report = {
            "version": core.__version__,
            "computer": pc.to_dict(),
            "checks": [asdict(c) for c in checks],
        }
        print(json.dumps({**report, "ready": ready, "summary": summary}, indent=2))
        return 0 if ready else 1
    print(f"Oculyx {core.__version__} on {pc.os} ({pc.machine})")
    print(f"{pc.cpu_name}, {pc.cpu_threads} threads, {pc.ram_total_mb / 1024:.1f} GB memory")
    for gpu in pc.gpus:
        print(f"{gpu.name}, {gpu.vram_total_mb / 1024:.1f} GB, driver {gpu.driver}")
    print()
    for c in checks:
        print(f"  {'ok' if c.ok else '--'}  {c.name}: {c.detail}")
    print(f"\n{summary}")
    return 0 if ready else 1
