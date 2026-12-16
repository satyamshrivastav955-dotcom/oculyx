"""Detect the machine and classify it into a hardware tier.

Tier thresholds below are hypotheses. They will be revised from measurements
(see docs/DECISIONS.md and BENCHMARKS.md); no tier currently claims a measured capability.
"""

from __future__ import annotations

import enum
import os
import platform
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

import psutil

from oculyx.core.runtime_probe import ProviderCheck, probe_onnx_providers

MIN_USEFUL_VRAM_MB = 4096
LARGE_GPU_VRAM_MB = 10240


class Tier(enum.StrEnum):
    CPU = "cpu"
    GPU_SMALL = "gpu-small"  # 4 GB to under 10 GB; the 6 GB laptop GPU is the design target
    GPU_LARGE = "gpu-large"  # 10 GB and up
    JETSON = "jetson"
    APPLE_SILICON = "apple-silicon"


@dataclass(frozen=True)
class GpuInfo:
    name: str
    vram_total_mb: int
    vram_free_mb: int | None
    driver: str | None


@dataclass(frozen=True)
class HardwareReport:
    os: str
    machine: str
    cpu_name: str
    cpu_threads: int
    ram_total_mb: int
    gpus: tuple[GpuInfo, ...] = ()
    is_jetson: bool = False
    is_apple_silicon: bool = False
    onnx_providers: tuple[ProviderCheck, ...] = field(default=())

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class TierAssessment:
    tier: Tier
    reasons: tuple[str, ...]
    caveats: tuple[str, ...]


@dataclass
class Probes:
    """Everything that touches the real machine, injectable so tests need no hardware."""

    system: Callable[[], str] = platform.system
    machine: Callable[[], str] = platform.machine
    cpu_name: Callable[[], str] = lambda: _cpu_name()
    cpu_threads: Callable[[], int] = lambda: os.cpu_count() or 1
    ram_total_mb: Callable[[], int] = lambda: psutil.virtual_memory().total // (1024 * 1024)
    nvidia_smi: Callable[[], str | None] = lambda: _run_nvidia_smi()
    read_text: Callable[[str], str | None] = lambda path: _read_text(path)
    exists: Callable[[str], bool] = os.path.exists
    onnx_providers: Callable[[], list[ProviderCheck]] = probe_onnx_providers


def _cpu_name() -> str:
    if platform.system() == "Windows":
        try:
            import winreg

            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            with key:
                return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    elif platform.system() == "Linux":
        for line in (_read_text("/proc/cpuinfo") or "").splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


def _read_text(path: str) -> str | None:
    try:
        with open(path, "rb") as fh:
            return fh.read().decode("utf-8", "replace").replace("\x00", "")
    except OSError:
        return None


def _run_nvidia_smi() -> str | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    query = "name,memory.total,memory.free,driver_version"
    try:
        out = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [exe, f"--query-gpu={query}", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    return out.stdout


def parse_nvidia_smi(text: str | None) -> tuple[GpuInfo, ...]:
    gpus: list[GpuInfo] = []
    for line in (text or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4 or not parts[1].isdigit():
            continue
        free = int(parts[2]) if parts[2].isdigit() else None
        gpus.append(GpuInfo(parts[0], int(parts[1]), free, parts[3] or None))
    return tuple(gpus)


def detect_hardware(probes: Probes | None = None, *, check_runtimes: bool = True) -> HardwareReport:
    p = probes or Probes()
    system, machine = p.system(), p.machine()
    is_apple = system == "Darwin" and machine in ("arm64", "aarch64")
    is_jetson = False
    if system == "Linux" and machine in ("aarch64", "arm64"):
        model = (p.read_text("/proc/device-tree/model") or "").lower()
        is_jetson = "jetson" in model or p.exists("/etc/nv_tegra_release")
    return HardwareReport(
        os=system,
        machine=machine,
        cpu_name=p.cpu_name(),
        cpu_threads=p.cpu_threads(),
        ram_total_mb=p.ram_total_mb(),
        gpus=parse_nvidia_smi(p.nvidia_smi()),
        is_jetson=is_jetson,
        is_apple_silicon=is_apple,
        onnx_providers=tuple(p.onnx_providers()) if check_runtimes else (),
    )


def classify_tier(report: HardwareReport) -> TierAssessment:
    caveats: list[str] = []
    if report.is_apple_silicon:
        return TierAssessment(
            Tier.APPLE_SILICON,
            ("Apple Silicon detected",),
            ("Unmeasured: no Apple hardware has been benchmarked yet.",),
        )
    if report.is_jetson:
        return TierAssessment(
            Tier.JETSON,
            ("NVIDIA Jetson detected",),
            ("Unmeasured: no Jetson hardware has been benchmarked yet.",),
        )

    best = max(report.gpus, key=lambda g: g.vram_total_mb, default=None)
    if best is None:
        return TierAssessment(Tier.CPU, ("No NVIDIA GPU found",), tuple(_runtime_caveats(report)))
    if best.vram_total_mb < MIN_USEFUL_VRAM_MB:
        return TierAssessment(
            Tier.CPU,
            (f"GPU {best.name} has {best.vram_total_mb} MB, under the {MIN_USEFUL_VRAM_MB} MB floor",),
            tuple(_runtime_caveats(report)),
        )

    tier = Tier.GPU_LARGE if best.vram_total_mb >= LARGE_GPU_VRAM_MB else Tier.GPU_SMALL
    caveats = _runtime_caveats(report)
    cuda = next((c for c in report.onnx_providers if c.name == "CUDAExecutionProvider"), None)
    if report.onnx_providers and not (cuda and cuda.usable):
        why = "this onnxruntime build has no CUDA provider (needs onnxruntime-gpu)"
        if cuda and cuda.listed:
            why = cuda.detail or "CUDA provider failed to load"
        caveats.append(f"A GPU is present but ONNX Runtime cannot use it ({why}); ONNX would run on CPU.")
    return TierAssessment(tier, (f"GPU {best.name} with {best.vram_total_mb} MB VRAM",), tuple(caveats))


def _runtime_caveats(report: HardwareReport) -> list[str]:
    caveats = []
    for check in report.onnx_providers:
        if check.listed and not check.usable and check.name != "CPUExecutionProvider":
            caveats.append(f"{check.name} is listed but not usable: {check.detail}")
    return caveats
