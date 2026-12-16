"""`oculyx` command line. Only `doctor` exists so far."""

from __future__ import annotations

import argparse
import json
import sys

from oculyx import core
from oculyx.core.hardware import classify_tier, detect_hardware


def doctor(as_json: bool) -> int:
    report = detect_hardware()
    assessment = classify_tier(report)
    if as_json:
        payload = {
            "version": core.__version__,
            "hardware": report.to_dict(),
            "tier": assessment.tier.value,
            "reasons": assessment.reasons,
            "caveats": assessment.caveats,
        }
        print(json.dumps(payload, indent=2, default=str))
        return 0

    print(f"Oculyx {core.__version__}")
    print(f"OS:        {report.os} ({report.machine})")
    print(f"CPU:       {report.cpu_name}, {report.cpu_threads} threads")
    print(f"RAM:       {report.ram_total_mb} MB")
    for gpu in report.gpus:
        free = f", {gpu.vram_free_mb} MB free" if gpu.vram_free_mb is not None else ""
        print(f"GPU:       {gpu.name}, {gpu.vram_total_mb} MB{free}, driver {gpu.driver}")
    for check in report.onnx_providers:
        state = "ok" if check.usable else "NOT USABLE"
        extra = f" ({check.detail})" if check.detail else ""
        print(f"ONNX:      {check.name}: {state}{extra}")
    print(f"Tier:      {assessment.tier.value}")
    for line in assessment.reasons:
        print(f"  - {line}")
    for line in assessment.caveats:
        print(f"  ! {line}")
    print("No capability numbers are claimed for this tier yet; see BENCHMARKS.md.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oculyx")
    sub = parser.add_subparsers(dest="command", required=True)
    doc = sub.add_parser("doctor", help="detect hardware and report the tier")
    doc.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)
    if args.command == "doctor":
        return doctor(args.json)
    return 2


if __name__ == "__main__":
    sys.exit(main())
