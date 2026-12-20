"""Turn a Hugging Face repo snapshot into pinned manifest entries.

Reads file sizes and checksums from the Hugging Face API (metadata only, nothing is downloaded),
pins every URL to the repo's commit revision instead of `main`, and cross-checks the licence the
caller expects against the licence the repo declares.

Checksum choice per file: large files are stored in LFS and the API gives their sha256. Small files
are plain git blobs, and the API gives the git blob sha1 (a hash of the content with a size
header), which `fetch` can verify.
"""

from __future__ import annotations

import fnmatch
import json
import urllib.request
from typing import Any
from urllib.parse import quote

API = "https://huggingface.co/api"


class PinError(RuntimeError):
    pass


def fetch_repo_info(repo: str, repo_type: str) -> dict[str, Any]:
    kind = {"model": "models", "dataset": "datasets"}[repo_type]
    url = f"{API}/{kind}/{quote(repo, safe='/')}?blobs=true"
    with urllib.request.urlopen(url, timeout=60) as resp:  # noqa: S310 - fixed https host
        info: dict[str, Any] = json.load(resp)
        return info


def _declared_license(info: dict) -> str | None:
    card = info.get("cardData") or {}
    lic = card.get("license")
    if isinstance(lic, list):
        lic = lic[0] if lic else None
    if lic:
        return str(lic)
    for tag in info.get("tags", []):
        if tag.startswith("license:"):
            return str(tag).split(":", 1)[1]
    return None


def build_entries(
    info: dict,
    repo: str,
    repo_type: str,
    patterns: list[str],
    dest_prefix: str,
    expected_license: str,
    id_prefix: str,
) -> list[dict]:
    declared = _declared_license(info)
    if declared != expected_license:
        raise PinError(f"{repo}: declares licence {declared!r}, expected {expected_license!r}")
    revision = info["sha"]
    base = "datasets/" if repo_type == "dataset" else ""

    entries = []
    for sib in info["siblings"]:
        name = sib["rfilename"]
        if not any(fnmatch.fnmatch(name, pat) for pat in patterns):
            continue
        entry = {
            "id": f"{id_prefix}/{name}",
            "kind": repo_type,
            "url": f"https://huggingface.co/{base}{repo}/resolve/{revision}/{quote(name)}",
            "dest": f"{dest_prefix}/{name}",
            "size_bytes": sib["size"],
            "license": expected_license,
            "notes": f"{repo}@{revision[:12]}",
        }
        lfs = sib.get("lfs")
        if lfs:
            entry["sha256"] = lfs["sha256"]
        else:
            entry["git_sha1"] = sib["blobId"]
        entries.append(entry)
    if not entries:
        raise PinError(f"{repo}: no files matched {patterns}")
    return entries


def _toml_value(value: str | int) -> str:
    return str(value) if isinstance(value, int) else json.dumps(value)


def to_toml(entries: list[dict]) -> str:
    order = ("id", "kind", "url", "dest", "size_bytes", "sha256", "git_sha1", "license", "notes")
    blocks = []
    for entry in entries:
        lines = ["[[item]]"] + [f"{k} = {_toml_value(entry[k])}" for k in order if k in entry]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"
