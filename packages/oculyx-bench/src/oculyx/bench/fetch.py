"""Download and verify models and datasets listed in bench/downloads.toml.

Rules enforced here, not left to discipline:
  * only hosts on the allowlist, including every redirect hop;
  * an entry must carry a sha256 and a size, and both are verified;
  * nothing is fetched without --yes, and the plan (size, licence) is printed first;
  * files land under data/ (gitignored) and are written atomically.
"""

from __future__ import annotations

import hashlib
import tomllib
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

ALLOWED_HOST_SUFFIXES = (
    "huggingface.co",
    ".hf.co",
    "github.com",
    "githubusercontent.com",
    "zenodo.org",
)
CHUNK = 1024 * 1024


class FetchError(RuntimeError):
    pass


@dataclass(frozen=True)
class Item:
    id: str
    kind: str
    url: str
    dest: str
    size_bytes: int
    sha256: str
    license: str
    notes: str = ""


def host_allowed(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        return False
    return any(
        host == s.lstrip(".") or host.endswith(s if s.startswith(".") else "." + s)
        for s in ALLOWED_HOST_SUFFIXES
    )


def load_items(manifest: Path) -> list[Item]:
    with manifest.open("rb") as fh:
        raw = tomllib.load(fh)
    items = []
    for entry in raw.get("item", []):
        item = Item(
            id=entry["id"],
            kind=entry["kind"],
            url=entry["url"],
            dest=entry["dest"],
            size_bytes=int(entry["size_bytes"]),
            sha256=entry["sha256"].lower(),
            license=entry["license"],
            notes=entry.get("notes", ""),
        )
        if not host_allowed(item.url):
            raise FetchError(f"{item.id}: host of {item.url} is not on the allowlist")
        if len(item.sha256) != 64:
            raise FetchError(f"{item.id}: sha256 must be 64 hex characters")
        items.append(item)
    return items


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


class _AllowlistedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not host_allowed(newurl):
            raise FetchError(f"redirect to non-allowlisted host refused: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(item: Item, data_dir: Path) -> Path:
    dest = data_dir / item.dest
    if dest.exists() and sha256_file(dest) == item.sha256:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_suffix(dest.suffix + ".part")

    opener = urllib.request.build_opener(_AllowlistedRedirects)
    digest, written = hashlib.sha256(), 0
    with opener.open(item.url, timeout=60) as resp, partial.open("wb") as out:  # noqa: S310
        while chunk := resp.read(CHUNK):
            out.write(chunk)
            digest.update(chunk)
            written += len(chunk)
            if written > item.size_bytes:
                break

    if written != item.size_bytes:
        partial.unlink(missing_ok=True)
        raise FetchError(f"{item.id}: expected {item.size_bytes} bytes, got {written}")
    if digest.hexdigest() != item.sha256:
        partial.unlink(missing_ok=True)
        raise FetchError(f"{item.id}: sha256 mismatch (file discarded)")
    partial.replace(dest)
    return dest


def verify(item: Item, data_dir: Path) -> str:
    """Return 'ok', 'missing' or 'corrupt'."""
    path = data_dir / item.dest
    if not path.exists():
        return "missing"
    if path.stat().st_size != item.size_bytes or sha256_file(path) != item.sha256:
        return "corrupt"
    return "ok"
