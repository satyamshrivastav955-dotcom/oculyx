"""Generate the number tables in BENCHMARKS.md from committed result records.

Records live in `bench/records/<name>.json` and are committed; raw run output in `bench/results/`
is not. BENCHMARKS.md contains blocks like

    <!-- generated:b0_token_budget -->
    ...table...
    <!-- /generated:b0_token_budget -->

and `oculyx-bench report` rewrites each block from the record of the same name. CI runs
`oculyx-bench report --check`, which fails if any block differs from what its record produces.
So every number in a generated table traces to a record, and prose around the tables must not
restate numbers it cannot point to.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

BLOCK = re.compile(
    r"(<!-- generated:(?P<name>[A-Za-z0-9_.+-]+) -->\n)(?P<body>.*?)(<!-- /generated:(?P=name) -->)",
    re.DOTALL,
)


class ReportError(RuntimeError):
    pass


def _fmt(v: float | None, digits: int = 2) -> str:
    return "n/a" if v is None else f"{v:.{digits}f}"


def render_event_results(doc: dict) -> str:
    m, env = doc["metrics"], doc["env"]
    hw = env.get("hardware", {})
    gpu = (hw.get("gpus") or [{}])[0].get("name", "no GPU")
    lines = [
        f"Suite `{doc['suite']}`, system `{doc['system']}`: {m['clips']} clips, "
        f"{m['footage_s'] / 60:.1f} min of footage, tolerance +/-{m['tolerance_s']} s. "
        f"{gpu}, tier `{env.get('tier')}`, commit `{env.get('git')}`, {env.get('timestamp_utc')}.",
        "",
        "| label | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | FP / camera-day | median delay (s) |",  # noqa: E501
        "|---|---|---|---|---|---|---|---|---|",
    ]

    def ci(interval: list[float] | None) -> str:
        return "" if not interval else f" [{interval[0]:.2f}-{interval[1]:.2f}]"

    for name, s in [("all", m["overall"]), *sorted(m["per_label"].items())]:
        lines.append(
            f"| {name} | {s['tp']} | {s['fp']} | {s['fn']} | "
            f"{_fmt(s['precision'])}{ci(s.get('precision_ci95'))} | "
            f"{_fmt(s['recall'])}{ci(s.get('recall_ci95'))} | {_fmt(s['f1'])} | "
            f"{_fmt(s['fp_per_camera_day'], 1)} | {_fmt(s['alert_delay_median_s'])} |"
        )
    s = doc.get("system_stats")
    if s:
        lines += [
            "",
            f"Vision model: {s['candidates']} candidates, {s['confirmed']} confirmed, "
            f"{s.get('unconfirmed', s.get('unanswered', 0))} unsure (still alerted), "
            f"{s['rejected']} rejected; "
            f"median {_fmt(s['reasoner_latency_median_s'])} s, "
            f"max {_fmt(s['reasoner_latency_max_s'])} s per check; "
            f"median {s['visual_tokens_median']:.0f} visual tokens.",
        ]
    # Wall-clock throughput is deliberately not reported here: evaluation runs replay cached detections,
    # so their speed says nothing about live FPS. Speed has its own benchmark (B6).
    return "\n".join(lines) + "\n"


def render_b0(doc: dict) -> str:
    lines = [
        f"{doc['model']} on {doc['device']} ({doc['total_vram_mb']} MB), transformers "
        f"{doc['transformers']}, torch {doc['torch']}, bitsandbytes {doc.get('bitsandbytes', 'n/a')}, "
        f"allocator capped at {int(doc.get('vram_fraction', 0.95) * 100)}% of VRAM, {doc.get('date', 'n/a')}. "  # noqa: E501
        f"Weights resident: " + ", ".join(f"{k} {v} MB" for k, v in doc.get("weights_mb", {}).items()) + ".",
        "",
        "| Precision | Frames x resolution | Visual tokens | Prefill (s) | Peak VRAM (MB) |",
        "|---|---|---|---|---|",
    ]
    for r in doc["runs"]:
        shape = f"{r['frames']} x {r['resolution']}"
        if "error" in r:
            lines.append(f"| {r['precision']} | {shape} | | OOM | |")
        else:
            lines.append(
                f"| {r['precision']} | {shape} | {r['visual_tokens']} | {r['prefill_s']:.2f} | {r['peak_vram_mb']} |"  # noqa: E501
            )
    return "\n".join(lines) + "\n"


def render_verification(doc: dict[str, Any]) -> str:
    env, moments = doc["env"], doc["moments"]
    gpu = (env["hardware"].get("gpus") or [{}])[0].get("name", "no GPU")
    falls = sum(m["fall"] for m in moments)
    lines = [
        f"Suite `{doc['suite']}`: the same {falls} falls and {len(moments) - falls} everyday moments "
        f"for every row. Prompt `{doc['prompt']}`. {gpu}, commit `{env['git']}`, {env['timestamp_utc']}, "
        + ", ".join(f"{name} {v}" for name, v in doc["libraries"].items())
        + ".",
    ]
    for far, title in (
        (False, "As filmed"),
        (True, f"Imitated far camera ({doc['far_scale']:.0%} size)"),
    ):
        lines += [
            "",
            f"| {title} | Precision | Falls said yes to | Everyday moments said yes to | AUC [95% CI] "
            "| Visual tokens | Time (s) | GPU memory (MB) |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for r in sorted((r for r in doc["runs"] if r["far"] is far), key=lambda r: -r["auc"]):
            low, high = r["auc_ci95"]
            lines.append(
                f"| {_describe_view(r['view'])} | {r['precision']} | {r['falls_accepted']} of {r['falls']} | "
                f"{r['everyday_accepted']} of {r['everyday']} | {r['auc']:.3f} [{low:.3f}-{high:.3f}] | "
                f"{r['visual_tokens_median']:.0f} | {r['latency_median_s']:.2f} | {r['peak_vram_mb']} |"
            )
    return "\n".join(lines) + "\n"


def _describe_view(v: dict[str, Any]) -> str:
    what = {
        "full": f"whole picture, {v['side']} px",
        "crop": f"person only, {v['fovea_side']} px",
        "foveated": f"whole picture {v['context_side']} px + person {v['fovea_side']} px",
    }
    return f"{v['frames']} x {what[v['mode']]}"


RENDERERS: dict[str, Callable[[dict[str, Any]], str]] = {
    "oculyx.results/1": render_event_results,
    "oculyx.b0/1": render_b0,
    "oculyx.verification/1": render_verification,
}


def render(doc: dict) -> str:
    schema = doc.get("schema")
    if schema not in RENDERERS:
        raise ReportError(f"no renderer for record schema {schema!r}")
    return RENDERERS[schema](doc)


def load_records(directory: Path) -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.json"))}


def update(markdown: str, records: dict[str, dict]) -> tuple[str, list[str]]:
    """Return the regenerated markdown and the names of blocks that changed."""
    changed: list[str] = []
    missing: list[str] = []

    def replace(match: re.Match[str]) -> str:
        name = str(match["name"])
        if name not in records:
            missing.append(name)
            return str(match[0])
        body = render(records[name])
        if body != match.group("body"):
            changed.append(name)
        return f"{match.group(1)}{body}{match.group(4)}"

    out = BLOCK.sub(replace, markdown)
    if missing:
        raise ReportError(f"BENCHMARKS.md refers to records that do not exist: {missing}")
    return out, changed
