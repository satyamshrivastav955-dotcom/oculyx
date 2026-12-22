"""Download and verify models and datasets listed in bench/downloads.toml.

Rules enforced here, not left to discipline:
  * only hosts on the allowlist, including every redirect hop;
  * an entry must carry a size and a checksum, and both are verified. The checksum is the
    sha256 for large (LFS) files, or the git blob sha1 for small non-LFS files, which is the
    only content hash Hugging Face publishes for those;
  * nothing is fetched without --yes, and the plan (size, licence) is printed first;
  * files land under data/ (gitignored) and are written atomically.
"""

from __future__ import annotations

import hashlib
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ALLOWED_HOST_SUFFIXES = (
    "huggingface.co",
    ".hf.co",
    "github.com",
    "githubusercontent.com",
    "zenodo.org",
    "data.mendeley.com",
    "prod-dcd-datasets-public-files-eu-west-1.s3.eu-west-1.amazonaws.com",  # where Mendeley Data keeps files
    "images.cocodataset.org",
    "storage.googleapis.com",  # RF-DETR official weights (bucket rfdetr/)
)
CHUNK = 1024 * 1024
HEADERS = {"User-Agent": "dataset-fetch/1.0"}  # some hosts refuse Python's own name


class FetchError(RuntimeError):
    pass


@dataclass(frozen=True)
class Item:
    id: str
    kind: str
    url: str
    dest: str
    size_bytes: int
    license: str
    sha256: str = ""
    git_sha1: str = ""
    md5: str = ""  # only where the official host publishes nothing stronger (Zenodo)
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
            sha256=entry.get("sha256", "").lower(),
            git_sha1=entry.get("git_sha1", "").lower(),
            md5=entry.get("md5", "").lower(),
            license=entry["license"],
            notes=entry.get("notes", ""),
        )
        if not host_allowed(item.url):
            raise FetchError(f"{item.id}: host of {item.url} is not on the allowlist")
        if sum(bool(x) for x in (item.sha256, item.git_sha1, item.md5)) != 1:
            raise FetchError(f"{item.id}: give exactly one of sha256, git_sha1 or md5")
        if item.md5 and len(item.md5) != 32:
            raise FetchError(f"{item.id}: md5 must be 32 hex characters")
        if item.sha256 and len(item.sha256) != 64:
            raise FetchError(f"{item.id}: sha256 must be 64 hex characters")
        if item.git_sha1 and len(item.git_sha1) != 40:
            raise FetchError(f"{item.id}: git_sha1 must be 40 hex characters")
        items.append(item)
    return items


def _new_digest(item: Item, size: int) -> Any:
    """The hash named by the manifest. A git blob hash covers a 'blob <size>' header too."""
    if item.sha256:
        return hashlib.sha256()
    if item.md5:
        return hashlib.md5(usedforsecurity=False)  # noqa: S324 - the checksum the host publishes
    digest = hashlib.sha1(usedforsecurity=False)  # noqa: S324 - git object id, verified for integrity only
    digest.update(f"blob {size}\x00".encode())
    return digest


def _expected(item: Item) -> str:
    return item.sha256 or item.md5 or item.git_sha1


def file_digest(path: Path, item: Item) -> str:
    digest = _new_digest(item, path.stat().st_size)
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK):
            digest.update(chunk)
    return str(digest.hexdigest())


class _AllowlistedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        if not host_allowed(newurl):
            raise FetchError(f"redirect to non-allowlisted host refused: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(item: Item, data_dir: Path) -> Path:
    """Download one item. An interrupted download leaves a `.part` file that the next call resumes
    with an HTTP Range request; the checksum always covers the whole file, old bytes included."""
    dest = data_dir / item.dest
    if dest.exists() and file_digest(dest, item) == _expected(item):
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_suffix(dest.suffix + ".part")

    have = partial.stat().st_size if partial.exists() else 0
    if have > item.size_bytes:
        partial.unlink()
        have = 0
    digest = _new_digest(item, item.size_bytes)
    if have:
        with partial.open("rb") as fh:
            while chunk := fh.read(CHUNK):
                digest.update(chunk)

    request = urllib.request.Request(item.url, headers=HEADERS)  # noqa: S310 - host checked by load_items
    if have:
        request.add_header("Range", f"bytes={have}-")
    opener = urllib.request.build_opener(_AllowlistedRedirects)
    written = have
    try:
        with opener.open(request, timeout=60) as resp:
            status = getattr(resp, "status", 200)
            if have and status != 206:  # server ignored the range: start again
                digest, written = _new_digest(item, item.size_bytes), 0
                mode = "wb"
            else:
                mode = "ab" if have else "wb"
            with partial.open(mode) as out:
                while chunk := resp.read(CHUNK):
                    out.write(chunk)
                    digest.update(chunk)
                    written += len(chunk)
                    if written > item.size_bytes:
                        break
    except (OSError, urllib.error.URLError) as exc:
        raise FetchError(
            f"{item.id}: download interrupted at {written} of {item.size_bytes} bytes ({exc}); "
            "run fetch again to resume"
        ) from exc

    if written != item.size_bytes:
        if written > item.size_bytes:
            partial.unlink(missing_ok=True)
            raise FetchError(f"{item.id}: expected {item.size_bytes} bytes, got more; discarded")
        raise FetchError(
            f"{item.id}: expected {item.size_bytes} bytes, got {written}; run fetch again to resume"
        )
    if digest.hexdigest() != _expected(item):
        partial.unlink(missing_ok=True)
        raise FetchError(f"{item.id}: checksum mismatch (file discarded)")
    partial.replace(dest)
    return dest


def verify(item: Item, data_dir: Path) -> str:
    """Return 'ok', 'missing' or 'corrupt'."""
    path = data_dir / item.dest
    if not path.exists():
        return "missing"
    if path.stat().st_size != item.size_bytes or file_digest(path, item) != _expected(item):
        return "corrupt"
    return "ok"
