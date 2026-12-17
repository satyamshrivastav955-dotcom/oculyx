"""Repository hygiene check. Runs in CI and as an optional git pre-commit hook.

Catches the mistakes that have actually happened on this project or would hurt most if they did:
a NUL byte written into source by a shell heredoc, a recording or model file committed, anything
under data/, and secrets pasted into text.

    python tools/check_repo.py            # check every tracked file
    python tools/check_repo.py --staged   # check only staged files (pre-commit hook)

Install as a hook (optional, local only):
    git config core.hooksPath tools/hooks
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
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
        if suffix in BLOCKED_SUFFIXES:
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
    problems = check(tracked_files(args.staged), root)
    for p in problems:
        print(f"check_repo: {p}", file=sys.stderr)
    print(f"check_repo: {'FAILED' if problems else 'ok'} ({len(problems)} problem(s))")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
