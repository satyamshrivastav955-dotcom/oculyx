"""Download and verify models and datasets listed in bench/downloads.toml.

Rules enforced here, not left to discipline:
  * only hosts on the allowlist, including every redirect hop;
  * an entry must carry a size and a checksum, and both are verified. The checksum is the
    sha256 for large (LFS) files, or the git blob sha1 for small non-LFS files, which is the
    only content hash Hugging Face publishes for those;
  * nothing is fetched without --yes, and the plan (size, licence) is printed first;
  * files land under data/ (gitignored) and are written atomically.

An entry with `members` takes single files out of a large zip archive without downloading the rest. The named
list, next to the manifest, has the sha256 and the name of each, as `sha256sum` writes them.
"""

from __future__ import annotations

import hashlib
import http.client
import io
import time
import tomllib
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from itertools import count
from pathlib import Path, PurePosixPath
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
READ_AT_ONCE = 32 * CHUNK  # of neighbouring files in an archive
TRIES = 5
CONNECTIONS = 4  # for the files of an archive; each one is slow, and servers count requests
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
    members: tuple[tuple[str, str], ...] = ()  # sha256 and name; size_bytes is their sum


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
            members=_members(manifest.parent / entry["members"]) if "members" in entry else (),
        )
        if not host_allowed(item.url):
            raise FetchError(f"{item.id}: host of {item.url} is not on the allowlist")
        if sum(bool(x) for x in (item.sha256, item.git_sha1, item.md5, item.members)) != 1:
            raise FetchError(f"{item.id}: give exactly one of sha256, git_sha1, md5 or members")
        if item.md5 and len(item.md5) != 32:
            raise FetchError(f"{item.id}: md5 must be 32 hex characters")
        if item.sha256 and len(item.sha256) != 64:
            raise FetchError(f"{item.id}: sha256 must be 64 hex characters")
        if item.git_sha1 and len(item.git_sha1) != 40:
            raise FetchError(f"{item.id}: git_sha1 must be 40 hex characters")
        items.append(item)
    return items


def _members(listing: Path) -> tuple[tuple[str, str], ...]:
    rows = [r for r in listing.read_text(encoding="utf-8").splitlines() if r and not r.startswith("#")]
    out = []
    for row in rows:
        sha, _, name = row.partition("  ")
        inside = PurePosixPath(name)
        if len(sha) != 64 or not name or inside.is_absolute() or ".." in inside.parts or "\\" in name:
            raise FetchError(f"{listing.name}: not a checksum and a name inside the archive: {row!r}")
        out.append((sha.lower(), name))
    return tuple(out)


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


class _RemoteFile(io.RawIOBase):
    """A file on a server, read in pieces. The last piece is kept, so neighbours can be loaded at once."""

    def __init__(self, url: str) -> None:
        self.url, self.pos = url, 0
        self.opener = urllib.request.build_opener(_AllowlistedRedirects)
        self.start, self.piece = 0, b""
        self.size = 0
        self.load(0, 1)

    def load(self, start: int, end: int) -> None:
        """Bytes `start` to `end`, the last one excluded. Waits if the server asks for it."""
        request = urllib.request.Request(self.url, headers=HEADERS)  # noqa: S310 - host checked by load_items
        request.add_header("Range", f"bytes={start}-{end - 1}")
        for attempt in range(1, TRIES + 1):
            try:
                with self.opener.open(request, timeout=60) as resp:
                    if resp.status != 206:
                        raise FetchError(f"{self.url}: the server cannot send a part of a file")
                    piece = resp.read()
                    total = resp.headers["Content-Range"].rpartition("/")[2]
                    left = resp.headers.get("X-RateLimit-Remaining", "9")
                    wait = float(resp.headers.get("Retry-After", 60)) if int(left) < 1 else 0.0
                if len(piece) != end - start:
                    raise OSError(f"got {len(piece)} of {end - start} bytes")
            except urllib.error.HTTPError as exc:
                if exc.code not in (429, 500, 502, 503, 504) or attempt == TRIES:
                    raise FetchError(f"{self.url}: {exc}") from exc
                time.sleep(float(exc.headers.get("Retry-After", 5 * attempt)))
            except (OSError, http.client.HTTPException) as exc:
                if attempt == TRIES:
                    raise FetchError(f"{self.url}: {exc}; run fetch again to continue") from exc
                time.sleep(5 * attempt)
            else:
                self.start, self.piece, self.size = start, piece, int(total)
                time.sleep(wait)
                return

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        self.pos = offset + {io.SEEK_SET: 0, io.SEEK_CUR: self.pos, io.SEEK_END: self.size}[whence]
        return self.pos

    def read(self, size: int = -1) -> bytes:
        end = self.size if size < 0 else min(self.pos + size, self.size)
        if end <= self.pos:
            return b""
        if self.pos < self.start or end > self.start + len(self.piece):
            self.load(self.pos, end)
        found = self.piece[self.pos - self.start : end - self.start]
        self.pos = end
        return found


def _neighbours(archive: zipfile.ZipFile, wanted: set[str]) -> Iterator[tuple[int, int, list[str]]]:
    """Where in the archive the wanted files are. Those that follow each other are loaded together."""
    infos = sorted(archive.infolist(), key=lambda i: i.header_offset)
    ends = [i.header_offset for i in infos[1:]] + [archive.start_dir]
    start, stop, names = 0, 0, list[str]()
    for info, end in zip(infos, ends, strict=True):
        if info.filename not in wanted:
            continue
        if names and (info.header_offset != stop or end - start > READ_AT_ONCE):
            yield start, stop, names
            names = []
        if not names:
            start = info.header_offset
        names.append(info.filename)
        stop = end
    if names:
        yield start, stop, names


def _member_items(item: Item) -> dict[str, Item]:
    return {
        name: replace(item, members=(), sha256=sha, dest=f"{item.dest}/{name}") for sha, name in item.members
    }


def _fetch_members(item: Item, data_dir: Path) -> Path:
    """Complete files are kept, so an interrupted download continues where it stopped."""
    files = _member_items(item)
    left = {n for n, f in files.items() if not _intact(data_dir / f.dest, f)}
    if not left:
        return data_dir / item.dest
    with zipfile.ZipFile(_RemoteFile(item.url)) as archive:
        if absent := left - set(archive.namelist()):
            raise FetchError(f"{item.id}: not in the archive: {sorted(absent)[0]}")
        pieces = list(_neighbours(archive, left))
    counted = count(len(files) - len(left) + 1)

    def take(share: list[tuple[int, int, list[str]]]) -> None:
        remote = _RemoteFile(item.url)
        with zipfile.ZipFile(remote) as archive:
            for start, stop, names in share:
                remote.load(start, stop)
                for name in names:
                    _save_member(files[name], archive.read(name), data_dir)
                    print(f"\r{next(counted)} of {len(files)} files", end="", flush=True)

    with ThreadPoolExecutor(CONNECTIONS) as pool:
        list(pool.map(take, [share for i in range(CONNECTIONS) if (share := pieces[i::CONNECTIONS])]))
    print()
    return data_dir / item.dest


def _save_member(item: Item, content: bytes, data_dir: Path) -> None:
    dest = data_dir / item.dest
    if hashlib.sha256(content).hexdigest() != item.sha256:
        raise FetchError(f"{item.id}: checksum mismatch in {item.dest} (file discarded)")
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_suffix(dest.suffix + ".part")
    partial.write_bytes(content)
    partial.replace(dest)


def _intact(path: Path, item: Item) -> bool:
    return path.is_file() and file_digest(path, item) == _expected(item)


def fetch(item: Item, data_dir: Path) -> Path:
    """Download one item. An interrupted download leaves a `.part` file that the next call resumes
    with an HTTP Range request; the checksum always covers the whole file, old bytes included."""
    if item.members:
        return _fetch_members(item, data_dir)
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
    if item.members:
        files = _member_items(item).values()
        found = [f for f in files if (data_dir / f.dest).exists()]
        if any(not _intact(data_dir / f.dest, f) for f in found):
            return "corrupt"
        return "ok" if len(found) == len(files) else "missing"
    path = data_dir / item.dest
    if not path.exists():
        return "missing"
    if path.stat().st_size != item.size_bytes or file_digest(path, item) != _expected(item):
        return "corrupt"
    return "ok"
