"""Does the posture of the body tell more than its outline?

    python experiments/posture.py see        finds the postures in every clip; about 80 minutes on the GPU
    python experiments/posture.py design     both ways as the whole product, on the people it was designed on,
                                             each judged by networks that never saw them (posture_model.py cv)
    python experiments/posture.py check      both ways as the whole product, on people who shaped neither
    python experiments/posture.py slow       design people again, the rules alone, when fewer pictures arrive

The rule by which this decides was committed before the posture rule was built, in docs/ROADMAP.md.
The network is trained by posture_model.py on the other people.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from oculyx.bench.cli import make_system, rule_system, settings_from
from oculyx.bench.full_system import FullSystem
from oculyx.bench.metrics import match_clip
from oculyx.bench.rule_system import Rows
from oculyx.bench.runner import environment
from oculyx.bench.schema import ClipRecord, Prediction, load_suite
from oculyx.bench.whole_clips import AFTER_S, FALL
from oculyx.core.interfaces import EventRule
from oculyx.perceive.rules.fall import FallRule
from oculyx.perceive.rules.posture import PostureNet, PostureRule

SUITES = Path("data/suites")
UNSEEN = Path("data/cache/poses/unseen")
OUTLINE, POSTURE = [["detector.size=" + size] for size in ("nano", "pose")]


def _subject(clip: ClipRecord) -> int:
    return int(clip.conditions["subject"])


DESIGN: dict[str, Callable[[ClipRecord], bool]] = {
    "caucafall": lambda c: _subject(c) <= 5,
    "gmdcsa24": lambda c: _subject(c) <= 3,
    "hare": lambda c: c.conditions["part"] == "val",
}


def clips(group: str) -> dict[str, list[ClipRecord]]:
    """The people on whom the posture rule is designed, or the others, on whom it is only checked."""
    wanted = group == "design"
    return {name: [c for c in load_suite(SUITES / name) if of(c) is wanted] for name, of in DESIGN.items()}


def is_fall(suite: str, clip: ClipRecord) -> bool:
    return clip.conditions["shows"] == FALL if suite == "hare" else bool(clip.events)


def judge(suite: str, clip: ClipRecord, system: FullSystem) -> dict[str, Any]:
    """HARE says only which clips show a fall, so an alarm anywhere counts; the others also say when."""
    alarms = system.process_clip(clip)
    if suite == "hare":
        right = [a for a in alarms if a.alert_time_s <= clip.duration_s + AFTER_S]
        found = bool(right)
    else:
        right = alarms
        found = bool(clip.events) and len(match_clip(clip.events, alarms, 2.0)[0]) == len(clip.events)
    return {
        "suite": suite,
        "clip": clip.clip_id,
        "fall": is_fall(suite, clip),
        "alarms": [round(a.alert_time_s, 3) for a in right],
        "found": found if is_fall(suite, clip) else None,
    }


class Unseen:
    """The rules, with networks that were trained without the person in the clip."""

    def __init__(self) -> None:
        self.folds = json.loads((UNSEEN / "folds.json").read_text(encoding="utf-8"))
        self.nets = {name: PostureNet(UNSEEN / name) for name in set(self.folds.values())}
        self.clip = ""

    def __call__(self) -> list[EventRule]:
        return [FallRule(), PostureRule(net=self.nets[self.folds[self.clip]] if self.clip else None)]


def compare(group: str, out: Path | None) -> None:
    env, systems, rows = environment(), {}, {}
    for name, settings in (("outline", OUTLINE), ("posture", POSTURE)):
        system = make_system("shipped", settings)
        assert isinstance(system, FullSystem)
        unseen = Unseen() if group == "design" and name == "posture" else None
        if unseen:
            system.rule.rules = unseen
        rows[name] = []
        for suite, cs in clips(group).items():
            for clip in cs:
                if unseen:
                    unseen.clip = clip.clip_id
                rows[name].append(judge(suite, clip, system))
        systems[name] = system.name
        for suite in DESIGN:
            of = [r for r in rows[name] if r["suite"] == suite]
            falls, others = [r for r in of if r["fall"]], [r for r in of if not r["fall"]]
            print(
                f"{name:8} {suite:10} {sum(r['found'] for r in falls)} of {len(falls)} falls, "
                f"false alarm in {sum(bool(r['alarms']) for r in others)} of {len(others)} other clips"
            )
    if out is None:
        return
    doc = {"schema": "oculyx.posture/1", "env": env, "systems": systems, "clips": rows}
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(out)


CHECK_S = 0.9  # what the vision model usually takes
RATES: dict[str, Callable[[Rows], Rows]] = {
    "10 a second": lambda rows: rows,
    "8 a second: 0.4 s without any in every 2 s, as during a check": lambda rows: [
        r for r in rows if r[0] % 2.0 >= 0.4
    ],
    "5 a second": lambda rows: rows[::2],
    "3.3 a second": lambda rows: rows[::3],
    "2 a second": lambda rows: rows[::5],
}


def _slow(job: tuple[str, str]) -> list[dict[str, Any]]:
    name, suite = job
    system = rule_system(settings_from(OUTLINE if name == "outline" else POSTURE))
    if name == "posture":
        system.rules = unseen = Unseen()
    out = []
    for rate, change in RATES.items():
        found = false = 0
        for clip in clips("design")[suite]:
            if name == "posture":
                unseen.clip = clip.clip_id
            times = [
                c.ts_detect for _, _, cs in system.replay(clip, change(system.seen(clip).rows)) for c in cs
            ]
            if not is_fall(suite, clip):
                false += bool(times)
            elif suite == "hare":
                found += bool(times)
            else:
                alarms = [Prediction("fall", t + CHECK_S) for t in times]
                found += bool(match_clip(clip.events, alarms, 2.0)[0])
        out.append({"way": name, "suite": suite, "rate": rate, "found": found, "false": false})
    return out


def slow(out: Path) -> None:
    env, everybody = environment(), [(s, c) for s, cs in clips("design").items() for c in cs]
    with ProcessPoolExecutor(6) as pool:
        rows = [
            r
            for part in pool.map(_slow, [(w, s) for w in ("outline", "posture") for s in DESIGN])
            for r in part
        ]
    falls = sum(is_fall(s, c) for s, c in everybody)
    doc = {
        "schema": "oculyx.posture-slow/1",
        "env": env,
        "falls": falls,
        "others": len(everybody) - falls,
        "rows": rows,
    }
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("what", choices=["see", "design", "check", "slow"])
    parser.add_argument("--records", type=Path, default=Path("bench/records"))
    args = parser.parse_args()
    if args.what == "slow":
        slow(args.records / "posture-slow-dev.json")
    elif args.what != "see":
        compare(args.what, args.records / "posture.json" if args.what == "check" else None)
    else:
        rule_system(settings_from(POSTURE)).prepare(
            [c for group in ("design", "check") for cs in clips(group).values() for c in cs]
        )


if __name__ == "__main__":
    main()
