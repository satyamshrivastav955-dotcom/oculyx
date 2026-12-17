"""`oculyx-bench` command line."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from oculyx.bench import fetch as fetch_mod
from oculyx.bench import gate, pin_hf, synthetic
from oculyx.bench.runner import format_markdown, run_suite, write_results
from oculyx.bench.schema import LabelError, load_suite
from oculyx.bench.systems import NullSystem, ToyEventBaseline

SYSTEMS = {"null": NullSystem, "toy-bgsub": ToyEventBaseline}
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

    results = run_suite(args.suite, clips, SYSTEMS[args.system](), args.tolerance)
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
    wanted = args.ids or list(items)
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
    run.add_argument("--system", choices=sorted(SYSTEMS), default="toy-bgsub")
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

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
