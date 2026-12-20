"""`oculyx-bench` command line."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from oculyx.bench import fetch as fetch_mod
from oculyx.bench import gate, omnifall, pin_hf, report, synthetic
from oculyx.bench.runner import format_markdown, run_suite, write_results
from oculyx.bench.schema import LabelError, load_suite
from oculyx.bench.systems import NullSystem, ToyEventBaseline
from oculyx.core.config import OculyxConfig

SYSTEMS = {"null": NullSystem, "toy-bgsub": ToyEventBaseline}


def settings_from(overrides: list[str]) -> OculyxConfig:
    """The product's default settings with `SECTION.KEY=VALUE` changes."""
    values: dict[str, dict[str, str]] = {}
    for item in overrides:
        name, _, value = item.partition("=")
        section, _, key = name.partition(".")
        values.setdefault(section, {})[key] = value
    return OculyxConfig.model_validate(values)


def make_system(spec: str, overrides: list[str] | None = None):
    """`null`, `toy-bgsub`, or the product's own pipeline with its default settings: `rule` stops after
    the fall rule, `shipped` adds the vision model. The last two need the ml dependency group."""
    if spec in SYSTEMS:
        return SYSTEMS[spec]()
    if spec not in ("rule", "shipped"):
        raise SystemExit(f"unknown system {spec!r}")
    from oculyx.perceive.bench_system import AnalysisSettings, PerceiveFallSystem

    cfg = settings_from(overrides or [])
    analysis = AnalysisSettings(cfg.camera.fps, cfg.camera.max_side)
    rule = PerceiveFallSystem(cfg.detector.size, cfg.detector.threshold, analysis)
    if spec == "rule":
        return rule
    from oculyx.reason.bench_system import ConfirmedFallSystem
    from oculyx.reason.transformers_reasoner import TransformersReasoner, reasoner_name
    from oculyx.reason.views import ViewConfig

    v = cfg.vision
    view = ViewConfig(v.view, v.frames)
    return ConfirmedFallSystem(
        rule,
        lambda: TransformersReasoner(precision=v.precision, view=view),
        reasoner_name(v.precision, view),
        v,
    )


def filter_clips(clips, where: list[str], where_not: list[str]):
    """Keep clips whose `conditions` match every KEY=VALUE in `where` and none in `where_not`."""

    def match(clip, cond):
        key, _, value = cond.partition("=")
        return str(clip.conditions.get(key)) == value

    return [c for c in clips if all(match(c, w) for w in where) and not any(match(c, w) for w in where_not)]


DEFAULT_DATA = Path("data")
DEFAULT_RESULTS = Path("bench/results")
DEFAULT_MANIFEST = Path("bench/downloads.toml")


def cmd_gen_synthetic(args) -> int:
    files = synthetic.generate(args.out, seed=args.seed)
    print(f"wrote {len(files)} synthetic clips to {args.out}")
    return 0


def cmd_run(args) -> int:
    suite_dir = args.suite_dir
    if args.suite == "synthetic" and not suite_dir:
        suite_dir = args.data / "suites" / "synthetic"
        synthetic.generate(suite_dir, seed=args.seed)
    if not suite_dir:
        print("error: pass --suite-dir for non-synthetic suites", file=sys.stderr)
        return 2
    try:
        clips = load_suite(Path(suite_dir))
    except LabelError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    clips = filter_clips(clips, args.where, args.where_not)
    if not clips:
        print("error: no clips left after --where/--where-not filters", file=sys.stderr)
        return 2
    suite_name = (
        args.suite + "".join(f"[{w}]" for w in args.where) + "".join(f"[!{w}]" for w in args.where_not)
    )
    results = run_suite(suite_name, clips, make_system(args.system, args.set), args.tolerance)
    path = write_results(results, args.results)
    print(format_markdown(results))
    print(f"results: {path}")
    if args.baseline:
        failures = gate.check(results, args.baseline)
        for line in failures:
            print(f"GATE FAIL: {line}", file=sys.stderr)
        if failures:
            return 1
        print("gate: passed")
    return 0


def cmd_check(args) -> int:
    results = json.loads(args.results_file.read_text(encoding="utf-8"))
    failures = gate.check(results, args.baseline)
    for line in failures:
        print(f"GATE FAIL: {line}", file=sys.stderr)
    return 1 if failures else 0


def cmd_plan(args) -> int:
    items = fetch_mod.load_items(args.manifest)
    total = 0
    for it in items:
        total += it.size_bytes
        print(f"{it.id:32} {it.size_bytes / 1e6:10.1f} MB  {it.license:18} {it.url}")
    print(f"total: {total / 1e9:.2f} GB in {len(items)} items")
    return 0


def cmd_fetch(args) -> int:
    items = {i.id: i for i in fetch_mod.load_items(args.manifest)}
    wanted = []
    for spec in args.ids or list(items):
        # "Qwen/Qwen3-VL-2B-Instruct/" means every file of that repository
        group = [i for i in items if i.startswith(spec)] if spec.endswith("/") else []
        wanted += group or [spec]
    unknown = [i for i in wanted if i not in items]
    if unknown:
        print(f"error: unknown ids {unknown}", file=sys.stderr)
        return 2
    total = sum(items[i].size_bytes for i in wanted)
    print(f"{len(wanted)} item(s), {total / 1e9:.2f} GB into {args.data}")
    if not args.yes:
        print("dry run: add --yes to download", file=sys.stderr)
        return 0
    for item_id in wanted:
        path = fetch_mod.fetch(items[item_id], args.data)
        print(f"ok  {item_id} -> {path}")
    return 0


def cmd_pin_hf(args) -> int:
    info = pin_hf.fetch_repo_info(args.repo, args.type)
    entries = pin_hf.build_entries(
        info, args.repo, args.type, args.include, args.dest, args.license, args.id_prefix or args.repo
    )
    text = pin_hf.to_toml(entries)
    total = sum(e["size_bytes"] for e in entries)
    print(f"{len(entries)} files, {total / 1e6:.1f} MB, revision {info['sha']}", file=sys.stderr)
    if args.append:
        with args.manifest.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write("\n" + text)
        print(f"appended to {args.manifest}", file=sys.stderr)
    else:
        print(text)
    return 0


def cmd_import_omnifall(args) -> int:
    old, _, new = args.path_replace.partition("=")
    result = omnifall.import_dataset(
        args.labels, args.dataset, args.media, args.out, (old, new), args.camera_prefix
    )
    print(f"{result['clips']} clips written, {result['falls']} fall events, {len(result['missing'])} missing")
    for m in result["missing"][:5]:
        print(f"  missing: {m}", file=sys.stderr)
    return 1 if result["missing"] else 0


def cmd_report(args) -> int:
    records = report.load_records(args.records)
    text = args.markdown.read_text(encoding="utf-8")
    new, changed = report.update(text, records)
    if args.check:
        for name in changed:
            print(f"out of date: block {name!r} differs from bench/records/{name}.json", file=sys.stderr)
        print(
            "report: "
            + ("up to date" if not changed else f"{len(changed)} block(s) stale; run oculyx-bench report")
        )
        return 1 if changed else 0
    if changed:
        args.markdown.write_text(new, encoding="utf-8", newline="\n")
    print(f"report: regenerated {len(changed)} block(s) from {len(records)} record(s)")
    return 0


def cmd_verify(args) -> int:
    bad = 0
    for item in fetch_mod.load_items(args.manifest):
        state = fetch_mod.verify(item, args.data)
        bad += state == "corrupt"
        print(f"{state:8} {item.id}")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oculyx-bench")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("gen-synthetic", help="write the synthetic suite")
    gen.add_argument("--out", type=Path, default=DEFAULT_DATA / "suites" / "synthetic")
    gen.add_argument("--seed", type=int, default=0)
    gen.set_defaults(func=cmd_gen_synthetic)

    run = sub.add_parser("run", help="run a system over a suite")
    run.add_argument("--suite", default="synthetic")
    run.add_argument("--suite-dir", type=Path)
    run.add_argument(
        "--system",
        default="toy-bgsub",
        choices=[*SYSTEMS, "rule", "shipped"],
        help="shipped: what the product runs; rule: the same without the vision model",
    )
    run.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="SECTION.KEY=VALUE",
        help="change a product setting, e.g. vision.precision=bf16",
    )
    run.add_argument("--where", action="append", default=[], help="KEY=VALUE on clip conditions")
    run.add_argument("--where-not", action="append", default=[], help="exclude KEY=VALUE")
    run.add_argument("--tolerance", type=float, default=2.0)
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--data", type=Path, default=DEFAULT_DATA)
    run.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    run.add_argument("--baseline", type=Path, help="fail if metrics cross this baseline")
    run.set_defaults(func=cmd_run)

    chk = sub.add_parser("check", help="gate an existing results file")
    chk.add_argument("results_file", type=Path)
    chk.add_argument("--baseline", type=Path, required=True)
    chk.set_defaults(func=cmd_check)

    for name, func, helptext in (
        ("plan", cmd_plan, "list manifest items with size and licence"),
        ("fetch", cmd_fetch, "download manifest items (needs --yes)"),
        ("verify", cmd_verify, "check downloaded files against the manifest"),
    ):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
        p.add_argument("--data", type=Path, default=DEFAULT_DATA)
        if name == "fetch":
            p.add_argument("ids", nargs="*")
            p.add_argument("--yes", action="store_true")
        p.set_defaults(func=func)

    pin = sub.add_parser("pin-hf", help="print or append pinned manifest entries for a HF repo")
    pin.add_argument("repo", help="e.g. Qwen/Qwen3-VL-2B-Instruct")
    pin.add_argument("--type", choices=["model", "dataset"], default="model")
    pin.add_argument("--include", action="append", required=True, help="glob, repeatable")
    pin.add_argument("--dest", required=True, help="directory under data/")
    pin.add_argument("--license", required=True, help="expected licence; must match the repo")
    pin.add_argument("--id-prefix")
    pin.add_argument("--append", action="store_true")
    pin.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    pin.set_defaults(func=cmd_pin_hf)

    imp = sub.add_parser("import-omnifall", help="join OmniFall labels with the original videos")
    imp.add_argument("--dataset", required=True, help="OmniFall dataset column, e.g. GMDCSA24")
    imp.add_argument("--labels", type=Path, required=True)
    imp.add_argument("--media", type=Path, required=True, help="root holding <path>.mp4")
    imp.add_argument("--out", type=Path, required=True)
    imp.add_argument("--path-replace", default="", help="OLD=NEW applied to OmniFall paths")
    imp.add_argument("--camera-prefix")
    imp.set_defaults(func=cmd_import_omnifall)

    rep = sub.add_parser("report", help="regenerate BENCHMARKS.md tables from bench/records")
    rep.add_argument("--records", type=Path, default=Path("bench/records"))
    rep.add_argument("--markdown", type=Path, default=Path("BENCHMARKS.md"))
    rep.add_argument("--check", action="store_true", help="fail if any table is out of date")
    rep.set_defaults(func=cmd_report)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
