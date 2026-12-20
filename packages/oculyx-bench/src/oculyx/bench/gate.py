"""Regression gate: fail CI when a metric crosses the committed baseline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _lookup(metrics: dict[str, Any], dotted: str) -> Any:
    node: Any = metrics
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            raise KeyError(f"metric {dotted!r} not found in results")
        node = node[part]
    return node


def check(results: dict, baseline_path: Path) -> list[str]:
    """Return a list of failures; empty means the gate passed."""
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    failures = []
    for key in ("suite", "system"):
        if baseline.get(key) != results.get(key):
            failures.append(f"baseline is for {key}={baseline.get(key)!r}, results have {results.get(key)!r}")
    if failures:
        return failures

    metrics = results["metrics"]
    for dotted, floor in baseline.get("min", {}).items():
        value = _lookup(metrics, dotted)
        if value is None or value < floor:
            failures.append(f"{dotted} = {value} is below the minimum {floor}")
    for dotted, ceiling in baseline.get("max", {}).items():
        value = _lookup(metrics, dotted)
        if value is None or value > ceiling:
            failures.append(f"{dotted} = {value} is above the maximum {ceiling}")
    return failures
