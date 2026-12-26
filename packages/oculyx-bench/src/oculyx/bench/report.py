"""Generate the number tables in BENCHMARKS.md from committed result records.

Records live in `bench/records/<name>.json` and are committed; raw run output in `bench/results/`
is not. BENCHMARKS.md contains blocks like

    <!-- generated:b0_token_budget -->
    ...table...
    <!-- /generated:b0_token_budget -->

written from the record of the same name, and blocks that compare several runs of the fall benchmark,

    <!-- compare:falls
    Final version | gmdcsa24-dev__shipped-v3
    The rule alone | gmdcsa24-dev__rule-v3
    -->
    ...table with a row for each...
    <!-- /compare:falls -->

`oculyx-bench report` rewrites all of them. CI runs `oculyx-bench report --check`, which fails if any block
differs from what its records produce. So every number in a table traces to a record, and prose around the
tables must not restate numbers it cannot point to.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from oculyx.bench.metrics import match_clip
from oculyx.bench.schema import LabelledEvent, Prediction

BLOCK = re.compile(
    r"(?P<head><!-- generated:(?P<name>[A-Za-z0-9_.+-]+) -->\n)(?P<body>.*?)"
    r"(?P<tail><!-- /generated:(?P=name) -->)",
    re.DOTALL,
)
COMPARE = re.compile(
    r"(?P<head><!-- compare:(?P<name>[a-z-]+)\n(?P<rows>.*?)-->\n)(?P<body>.*?)"
    r"(?P<tail><!-- /compare:(?P=name) -->)",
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
        f"{gpu}, commit `{env.get('git')}`, {env.get('timestamp_utc')}.",
        "",
        "| Falls found | Falls missed | False alerts | Precision [95% CI] | Recall [95% CI] | F1 "
        "| False alerts per camera-day | Median delay (s) |",
        "|---|---|---|---|---|---|---|---|",
    ]

    def ci(interval: list[float] | None) -> str:
        return "" if not interval else f" [{interval[0]:.2f}-{interval[1]:.2f}]"

    s = m["overall"]
    lines.append(
        f"| {s['tp']} | {s['fn']} | {s['fp']} | {_fmt(s['precision'])}{ci(s.get('precision_ci95'))} | "
        f"{_fmt(s['recall'])}{ci(s.get('recall_ci95'))} | {_fmt(s['f1'])} | "
        f"{_fmt(s['fp_per_camera_day'], 0)} | {_fmt(s['alert_delay_median_s'])} |"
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
    # so their speed says nothing about a live camera. That is measured by experiments/speed.py.
    return "\n".join(lines) + "\n"


def _only_possible(doc: dict[str, Any]) -> int:
    """How many of the false alerts said no more than that a fall is possible."""
    unsure = {
        (a["clip"], round(a["ts"] + a["latency_s"], 3))
        for a in doc.get("system_stats", {}).get("assessments", [])
        if a.get("verdict") == "unconfirmed"
    }
    count = 0
    for clip in doc["per_clip"]:
        events = [LabelledEvent(*e) for e in clip["events"]]
        alerts = [Prediction(*p) for p in clip["predictions"]]
        _, false, _ = match_clip(events, alerts, doc["metrics"]["tolerance_s"])
        count += sum((clip["clip"], p.alert_time_s) in unsure for p in false)
    return count


def render_comparison(rows: list[tuple[str, dict[str, Any]]]) -> str:
    lines = [
        "| | Falls found | False alerts | Recall [95% CI] | Precision [95% CI] | Median delay (s) | Code |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, doc in rows:
        s = doc["metrics"]["overall"]
        possible = _only_possible(doc)
        (r0, r1), (p0, p1) = s["recall_ci95"], s["precision_ci95"]
        lines.append(
            f"| {name} | {s['tp']} of {s['tp'] + s['fn']} | {s['fp']}"
            + (f', {possible} of them only "possible"' if possible else "")
            + f" | {_fmt(s['recall'])} [{r0:.2f}-{r1:.2f}] | {_fmt(s['precision'])} [{p0:.2f}-{p1:.2f}] | "
            f"{_fmt(s['alert_delay_median_s'])} | `{doc['env']['git']}` |"
        )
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


def _origin(env: dict[str, Any]) -> str:
    gpu = (env["hardware"].get("gpus") or [{}])[0].get("name", "no GPU")
    return f"{gpu}, commit `{env['git']}`, {env['timestamp_utc']}"


def _short(v: float) -> str:
    """At most one decimal, and none for a whole number."""
    return f"{v:.1f}".removesuffix(".0")


def render_verification(doc: dict[str, Any]) -> str:
    moments = doc["moments"]
    falls = sum(m["fall"] for m in moments)
    lines = [
        f"Suite `{doc['suite']}`: the same {falls} falls and {len(moments) - falls} everyday moments "
        f"for every row. Prompt `{doc['prompt']}`. {_origin(doc['env'])}, "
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


def render_timing(doc: dict[str, Any]) -> str:
    lines = [
        f"Suite `{doc['suite']}`, the rule alone. {_origin(doc['env'])}.",
        "",
        f"| Pictures that arrive | Falls found of {doc['falls']} | False alerts | Median delay (s) |",
        "|---|---|---|---|",
    ]
    for r in doc["rows"]:
        average = f" (average of {r['repeats']} random draws)" if r["repeats"] > 1 else ""
        lines.append(
            f"| {r['name']}{average} | {_short(r['found'])} | {_short(r['false'])} | {r['delay_s']:.2f} |"
        )
    g = doc["getting_up"]
    lines += [
        "",
        f"Getting up, imitated by playing each fall backwards after it: noticed in {g['recovered']} of "
        f"{g['falls']}, typically {g['delay_median_s']:.1f} s after it happened. "
        f"{g['still down']} counted as still down and {g['lost']} as lost from view.",
    ]
    return "\n".join(lines) + "\n"


def render_pictures(doc: dict[str, Any]) -> str:
    lines = [
        f"Suite `{doc['suite']}`, {doc['falls']} falls. {_origin(doc['env'])}.",
        "",
        "| Picture | Brightness of 255 (median) | Oculyx says that it cannot see | Pictures with a clearly "
        "seen person | Rule: found, false | With the vision model: found, false | Unsure |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in doc["rows"]:
        rule, shipped = r["rule"], r["shipped"]
        lines.append(
            f"| {r['name']} | {r['brightness_median']:.0f} | in {r['warned']:.0%} of the clips "
            f"| {r['person_seen']:.0%} | {rule['found']}, {rule['false']} "
            f"| {shipped['found']}, {shipped['false']} | {shipped['unsure']} |"
        )
    return "\n".join(lines) + "\n"


def render_speed(doc: dict[str, Any]) -> str:
    before = doc["computer_before"]
    situations = {
        "as_fast_as_possible": "Recorded video, as fast as possible",
        "watching": "Camera, vision model idle",
        "watching_with_usual_threads": "The same with PyTorch's usual number of threads",
        "watching_slowed_down": "The same, if Windows were allowed to slow down a hidden program",
        "watching_while_checking": "Camera, vision model checking falls without a pause",
        "watching_while_loading": "Camera, vision model loading (the product waits instead)",
        "watching_on_processor": "Camera, detector on the processor",
    }
    lines = [
        f"{doc['env']['hardware']['cpu_name']}, {_origin(doc['env'])}. Before the test, other programs used "
        f"{before['processor_percent']}% of the processor and {before['gpu_percent']}% of the graphics card.",
        "",
        "| Situation | Pictures per second | Time per picture: mean, median, slowest 5% (ms) "
        "| Longest gap (s) | Processor cores kept busy | GPU load | GPU clock (MHz) | GPU power (W) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for key, name in situations.items():
        r = doc[key]
        gpu, cores = r.get("gpu_percent"), r.get("cores_busy")
        cells = [
            f"{r['pictures_per_s']:.1f}",
            f"{r['ms_mean']:.0f}, {r['ms_p50']:.0f}, {r['ms_p95']:.0f}",
            _fmt(r["longest_gap_s"]) if "longest_gap_s" in r else "",
            f"{cores:.1f}" if cores is not None else "",
            f"{gpu}%" if gpu is not None else "",
            str(r["gpu_mhz"]) if gpu is not None else "",
            _short(r["gpu_watts"]) if gpu is not None else "",
        ]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    alone, busy = doc["vision_alone"], doc["vision_while_watching"]
    first, both = doc["memory_detector"], doc["memory_both"]
    lines += [
        "",
        "| Vision model | Verdict (s) | Description (s) |",
        "|---|---|---|",
        f"| alone | {alone['verdict_s']:.2f} | {alone['sentence_s']:.2f} |",
        f"| while watching | {busy['verdict_s']:.2f} | {busy['sentence_s']:.2f} |",
        "",
        "| | Loading (s) | System memory (MB) | Oculyx's peak GPU memory (MB) | All GPU memory in use (MB) |",
        "|---|---|---|---|---|",
        f"| detector | {doc['detector_load_s']} | {first['process_ram_mb']} | {first['gpu_peak_mb']} "
        f"| {first['gpu_used_mb']} |",
        f"| detector and vision model | + {doc['vision_load_s']} | {both['process_ram_mb']} "
        f"| {both['gpu_peak_mb']} | {both['gpu_used_mb']} of {both['gpu_total_mb']} |",
    ]
    return "\n".join(lines) + "\n"


def render_search(doc: dict[str, Any]) -> str:
    topics = doc["questions"]
    lines = [
        f"Suite `{doc['suite']}`: {doc['moments']} described moments, {len(topics)} topics, each asked for "
        f"in plain words and paraphrased. {_origin(doc['env'])}.",
        "",
        "| Description | Search by | Question | Precision | Recall | F1 | Right among the first five "
        "| Time per question (s) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in doc["runs"]:
        lines.append(
            f"| {r['description']} | {r['method']} | {r['question']} | {r['precision']:.2f} | "
            f"{r['recall']:.2f} | {r['f1']:.2f} | {r['right_in_first_5']:.0%} "
            f"| {_fmt(r['seconds_per_question'])} |"
        )
    for method, found in doc["names"].items():
        counts = ", ".join(f'"{name}" {n}' for name, n in found.items())
        lines += ["", f"Descriptions found by *{method}* for a name, which none of them contains: {counts}."]
    return "\n".join(lines) + "\n"


def render_detectors(doc: dict[str, Any]) -> str:
    lines = [
        f"Suite `{doc['suite']}`, cutoff {doc['threshold']}, {_origin(doc['env'])}.",
        "",
        f"| RF-DETR | Pictures with a person found | Falls found of {doc['falls']} | False alerts "
        "| Time per picture (ms, median) | GPU memory, peak (MB) |",
        "|---|---|---|---|---|---|",
    ]
    for r in doc["rows"]:
        lines.append(
            f"| {r['size']} | {r['person_seen']:.0%} | {r['found']} | {r['false']} | {r['ms_p50']} "
            f"| {r['gpu_peak_mb']} |"
        )
    return "\n".join(lines) + "\n"


def render_alarm_delay(doc: dict[str, Any]) -> str:
    rows, summary = doc["rows"], doc["summary"]
    steps = {
        "noticed_s": "The rule noticed the fall",
        "raised_s": "The vision model had checked it and the alarm was raised",
        "received_s": "The message had reached the receiver",
    }
    silent = ", ".join(f"`{name}`" for name in doc["without_alarm"]) or "none"
    lines = [
        f"Suite `{doc['suite']}`, {len(rows)} falls played at their real speed. {_origin(doc['env'])}.",
        "",
        "| Seconds after the labelled start of the fall | Median | Slowest |",
        "|---|---|---|",
    ]
    for key, name in steps.items():
        lines.append(f"| {name} | {summary[key]['median']:.1f} | {summary[key]['slowest']:.1f} |")
    lines += [
        "",
        f"From the rule noticing a fall to the message: {summary['from_noticed_to_received_s']:.1f} s "
        f"(median). Played without an alarm, so not counted: {silent}.",
    ]
    return "\n".join(lines) + "\n"


def render_memory_full(doc: dict[str, Any]) -> str:
    lines = [
        f"{_origin(doc['env'])}.",
        "",
        "| Situation | Time for a check (s) | Score | Verdict |",
        "|---|---|---|---|",
    ]
    for r in doc["rows"]:
        taken = r["taken_by_others_mb"]
        situation = r["situation"] + (f" ({taken} MB)" if taken else "")
        verdict = r["verdict"] + (f": {r['note']}" if r["note"] else "")
        lines.append(f"| {situation} | {r['seconds']:.2f} | {_fmt(r['score'])} | {verdict} |")
    return "\n".join(lines) + "\n"


def render_soak(doc: dict[str, Any]) -> str:
    lines = [
        f"{doc['minutes']:g} minutes of video without a pause. {_origin(doc['env'])}.",
        "",
        "| Video (min) | Real time (min) | Possible falls | Memory (MB) | GPU memory (MB) | Open handles "
        "| Threads | Time per picture (ms, median) | Database (KB) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for s in doc["samples"]:
        lines.append(
            f"| {s['video_min']} | {s['real_min']} | {s['incidents']} | {s['ram_mb']} | {s['gpu_mb']} "
            f"| {s['handles']} | {s['threads']} | {s['frame_ms_p50']} | {s['store_kb']} |"
        )
    end = doc["end"]
    verdicts = ", ".join(f"{n} {name}" for name, n in end["verdicts"].items())
    lines += [
        "",
        f"{end['incidents']} possible falls in {end['pictures']} pictures: {verdicts}. Without a picture or "
        f"clip: {end['without_picture_or_clip']}. Without a description: {end['without_description']}. "
        f"Database check: {end['database_check']}. After deleting everything, {end['files_left']} files were "
        "left.",
    ]
    return "\n".join(lines) + "\n"


def render_whole_clips(doc: dict[str, Any]) -> str:
    names = {
        "Fall": "**A fall**",
        "NGD": "Getting down",
        "NGU": "Getting up",
        "SIT": "Sitting",
        "WALK": "Walking",
    }
    clips = doc["clips"]
    falls = [c for c in clips if c["shows"] == "Fall"]
    people: dict[str, list[dict[str, Any]]] = {}
    for c in sorted(falls, key=lambda c: c["person"] or "~"):
        people.setdefault(c["person"] or "not named", []).append(c)
    minutes = sum(c["duration_s"] for c in clips) / 60
    lines = [
        f"Suite `{doc['suite']}`, system `{doc['system']}`: {len(clips)} clips, {minutes:.0f} minutes. "
        f"{_origin(doc['env'])}.",
        "",
        f'| The clip shows | Clips | With an alarm | Of these only "possible" | The rule alone '
        f"| The rule alone, last picture held for {doc['after_s']:g} s |",
        "|---|---|---|---|---|---|",
    ]
    for key, name in names.items():
        rows = [c for c in clips if c["shows"] == key]
        alarmed = [c for c in rows if c["alarms"]]
        possible = sum(all(v == "unconfirmed" for _, v in c["alarms"]) for c in alarmed)
        rule, late = sum(c["rule"] > 0 for c in rows), sum(c["rule_held"] > 0 for c in rows)
        lines.append(f"| {name} | {len(rows)} | {len(alarmed)} | {possible} | {rule} | {late} |")
    found = sum(bool(c["alarms"]) for c in falls)
    again = sum(len(c["alarms"]) > 1 for c in falls)
    low, high = doc["found_ci95"]
    lines += [
        "",
        f"Falls found: {found} of {len(falls)}, {found / len(falls):.2f} [{low:.2f}-{high:.2f}]. "
        f"With a second alarm in the same clip: {again}.",
        "",
        "| Person who falls | " + " | ".join(people) + " |",
        "|---|" + "---|" * len(people),
        "| Found | "
        + " | ".join(f"{sum(bool(c['alarms']) for c in v)} of {len(v)}" for v in people.values())
        + " |",
    ]
    return "\n".join(lines) + "\n"


def render_posture(doc: dict[str, Any]) -> str:
    """The same clips with and without the posture rule, both as the whole product."""
    names = {"hare": "HARE", "caucafall": "CAUCAFall", "gmdcsa24": "GMDCSA24"}
    old, new = doc["clips"]["outline"], doc["clips"]["posture"]
    pairs = list(zip(old, new, strict=True))
    lines = [
        *(f"{name.capitalize()}: `{doc['systems'][name]}`." for name in ("outline", "posture")),
        f"{_origin(doc['env'])}.",
        "",
        "| People of the check | Falls | Found by the outline | Found with the posture | Other clips "
        "| False alarm, outline | False alarm, posture |",
        "|---|---|---|---|---|---|---|",
    ]
    for suite, name in [*names.items(), (None, "**All**")]:
        of = [(a, b) for a, b in pairs if suite in (None, a["suite"])]
        falls, others = [p for p in of if p[0]["fall"]], [p for p in of if not p[0]["fall"]]
        found = [sum(p[i]["found"] for p in falls) for i in (0, 1)]
        false = [sum(bool(p[i]["alarms"]) for p in others) for i in (0, 1)]
        cells = [name, len(falls), *found, len(others), *false]
        lines.append("| " + " | ".join(str(c) for c in cells) + " |")
    falls = [p for p in pairs if p[0]["fall"]]
    gained = sum(b["found"] and not a["found"] for a, b in falls)
    lost = sum(a["found"] and not b["found"] for a, b in falls)
    lines += ["", f"Falls that only the second finds: {gained}. Falls that only the first finds: {lost}."]
    return "\n".join(lines) + "\n"


def render_posture_slow(doc: dict[str, Any]) -> str:
    lines = [
        f"People of the design: {doc['falls']} falls, {doc['others']} other clips. {_origin(doc['env'])}.",
        "",
        "| Pictures that arrive | Falls noticed, outline | Falls noticed, with posture "
        "| False reports, outline | False reports, with posture |",
        "|---|---|---|---|---|",
    ]
    for rate in dict.fromkeys(r["rate"] for r in doc["rows"]):
        total = {
            (way, what): sum(r[what] for r in doc["rows"] if r["rate"] == rate and r["way"] == way)
            for way in ("outline", "posture")
            for what in ("found", "false")
        }
        cells = [total[way, what] for what in ("found", "false") for way in ("outline", "posture")]
        lines.append(f"| {rate} | " + " | ".join(str(c) for c in cells) + " |")
    return "\n".join(lines) + "\n"


RENDERERS: dict[str, Callable[[dict[str, Any]], str]] = {
    "oculyx.results/1": render_event_results,
    "oculyx.b0/1": render_b0,
    "oculyx.verification/1": render_verification,
    "oculyx.robustness-timing/1": render_timing,
    "oculyx.robustness-pictures/1": render_pictures,
    "oculyx.speed/1": render_speed,
    "oculyx.alarm-delay/1": render_alarm_delay,
    "oculyx.search/1": render_search,
    "oculyx.detectors/1": render_detectors,
    "oculyx.memory-full/1": render_memory_full,
    "oculyx.soak/1": render_soak,
    "oculyx.whole-clips/1": render_whole_clips,
    "oculyx.posture/1": render_posture,
    "oculyx.posture-slow/1": render_posture_slow,
}


def render(doc: dict) -> str:
    schema = doc.get("schema")
    if schema not in RENDERERS:
        raise ReportError(f"no renderer for record schema {schema!r}")
    return RENDERERS[schema](doc)


def load_records(directory: Path) -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.json"))}


def _compared(match: re.Match[str]) -> list[tuple[str, str]]:
    """What a comparison names: a title and a record for each row."""
    rows = [line.rpartition("|") for line in match["rows"].splitlines() if line.strip()]
    return [(title.strip(), record.strip()) for title, _, record in rows]


def shown(markdown: str) -> set[str]:
    """Every record that the document shows."""
    compared = {record for match in COMPARE.finditer(markdown) for _, record in _compared(match)}
    return compared | {str(match["name"]) for match in BLOCK.finditer(markdown)}


def update(markdown: str, records: dict[str, dict]) -> tuple[str, list[str]]:
    """Return the regenerated markdown and the names of blocks that changed."""
    missing = sorted(shown(markdown) - set(records))
    if missing:
        raise ReportError(f"BENCHMARKS.md refers to records that do not exist: {missing}")
    changed: list[str] = []

    def replace(match: re.Match[str], body: str) -> str:
        if body != match["body"]:
            changed.append(str(match["name"]))
        return f"{match['head']}{body}{match['tail']}"

    def single(match: re.Match[str]) -> str:
        return replace(match, render(records[match["name"]]))

    def comparison(match: re.Match[str]) -> str:
        return replace(match, render_comparison([(t, records[r]) for t, r in _compared(match)]))

    out = COMPARE.sub(comparison, BLOCK.sub(single, markdown))
    return out, changed
