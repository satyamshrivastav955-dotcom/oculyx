"""Repository hygiene check. Runs in CI and as an optional git pre-commit hook.

Catches the mistakes that have actually happened on this project or would hurt most if they did:
a NUL byte written into source by a shell heredoc, a recording or model file committed, anything
under data/, secrets pasted into text, packages that use each other without saying so, and links in the
documents that lead nowhere.

    uv run python tools/check_repo.py            # check every tracked file
    uv run python tools/check_repo.py --staged   # check only staged files (pre-commit hook)

Install as a hook (optional, local only):
    git config core.hooksPath tools/hooks
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

TEXT_SUFFIXES = {
    ".py", ".md", ".toml", ".json", ".yml", ".yaml", ".html", ".txt", ".csv",
    ".cfg", ".ini", ".ts", ".tsx", ".js", ".css", ".astro", ".sh", ".ps1",
}  # fmt: skip
BLOCKED_SUFFIXES = {
    ".mp4", ".avi", ".mov", ".mkv", ".webm", ".npz",
    ".pt", ".pth", ".onnx", ".engine", ".gguf", ".safetensors", ".bin",
    ".db", ".sqlite", ".faiss",
}  # fmt: skip
DEMO = "apps/dashboard/src/demo/media/"  # acted, public clips with blurred people; see LICENSES.md
MAX_BYTES = 2 * 1024 * 1024
SIZE_EXEMPT = {"uv.lock"}
SECRET_PATTERNS = [
    re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(rb"\bhf_[A-Za-z0-9]{30,}\b"),
    re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(rb"\bsk-[A-Za-z0-9]{32,}\b"),
]


def tracked_files(staged: bool) -> list[str]:
    cmd = ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"] if staged else ["git", "ls-files"]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True)  # noqa: S603
    return [line for line in out.stdout.splitlines() if line]


def check(paths: list[str], root: Path) -> list[str]:
    problems = []
    for rel in paths:
        path = root / rel
        if rel.startswith("data/"):
            problems.append(f"{rel}: nothing under data/ may be committed")
            continue
        suffix = path.suffix.lower()
        if suffix in BLOCKED_SUFFIXES and not (rel.startswith(DEMO) and suffix == ".webm"):
            problems.append(f"{rel}: {suffix} files (recordings, weights, databases) may not be committed")
            continue
        if not path.exists():
            continue
        size = path.stat().st_size
        if size > MAX_BYTES and rel not in SIZE_EXEMPT:
            problems.append(f"{rel}: {size / 1e6:.1f} MB exceeds the {MAX_BYTES / 1e6:.0f} MB limit")
        if suffix in TEXT_SUFFIXES or path.name in {"LICENSE", ".gitignore", ".gitattributes"}:
            data = path.read_bytes()
            if b"\x00" in data:
                problems.append(f"{rel}: contains a NUL byte (usually a broken shell edit)")
            for pattern in SECRET_PATTERNS:
                if pattern.search(data):
                    problems.append(f"{rel}: looks like it contains a secret ({pattern.pattern[:24]!r}...)")
    return problems


def check_packages(root: Path) -> list[str]:
    """Every package declares the Oculyx packages that it imports, no others, and there is no circle."""
    problems, needs = [], {}
    for file in sorted(root.glob("packages/*/pyproject.toml")):
        name = file.parent.name
        dependencies = tomllib.loads(file.read_text(encoding="utf-8"))["project"].get("dependencies", [])
        declared = {d for d in dependencies if d.startswith("oculyx-")}
        code = "\n".join(p.read_text(encoding="utf-8") for p in (file.parent / "src").rglob("*.py"))
        used = {f"oculyx-{n}" for n in re.findall(r"^\s*(?:from|import) oculyx\.(\w+)", code, re.MULTILINE)}
        needs[name] = used - {name}
        problems += [f"{name}: imports {n} without declaring it" for n in sorted(needs[name] - declared)]
        problems += [f"{name}: declares {n} without importing it" for n in sorted(declared - needs[name])]
    try:
        TopologicalSorter(needs).prepare()
    except CycleError as exc:
        problems.append(f"packages depend on each other in a circle: {' -> '.join(exc.args[1])}")
    return problems


def prose(path: Path) -> str:
    """A document without its code examples, in which `#` and `](` mean something else."""
    return re.sub(r"^```.*?^```", "", path.read_text(encoding="utf-8"), flags=re.M | re.S)


def anchors(path: Path) -> set[str]:
    """The names that GitHub gives to the headings of a document."""
    names: set[str] = set()
    for heading in re.findall(r"^#+ +(.+?) *$", prose(path), re.M):
        text = re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", heading).lower()
        slug = re.sub(r"[^\w\- ]", "", text).replace(" ", "-")
        n = 0
        while (name := f"{slug}-{n}" if n else slug) in names:
            n += 1
        names.add(name)
    return names


def check_links(paths: list[str], root: Path) -> list[str]:
    """Every link from one document to a file, a picture or a heading in this repository leads there."""
    problems = []
    for rel in (p for p in paths if p.endswith(".md") and (root / p).exists()):
        for link in re.findall(r"\]\(([^)\s]+)\)", prose(root / rel)):
            if re.match(r"[a-z]+:", link):
                continue
            file, _, heading = link.partition("#")
            target = (root / rel).parent / file if file else root / rel
            if not target.exists():
                problems.append(f"{rel}: links to {link}, which does not exist")
            elif heading and heading not in anchors(target):
                problems.append(f"{rel}: links to {link}, but there is no such heading")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--staged", action="store_true")
    args = parser.parse_args()
    root = Path(
        subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    )
    files = tracked_files(args.staged)
    problems = check(files, root) + check_links(files, root) + check_packages(root)
    for p in problems:
        print(f"check_repo: {p}", file=sys.stderr)
    print(f"check_repo: {'FAILED' if problems else 'ok'} ({len(problems)} problem(s))")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
