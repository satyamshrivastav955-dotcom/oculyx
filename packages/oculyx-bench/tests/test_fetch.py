import hashlib
import textwrap

import pytest

from oculyx.bench import fetch


def manifest(tmp_path, url, sha="0" * 64, size=1):
    path = tmp_path / "m.toml"
    path.write_text(
        textwrap.dedent(
            f"""
            [[item]]
            id = "x"
            kind = "model"
            url = "{url}"
            dest = "models/x.bin"
            size_bytes = {size}
            sha256 = "{sha}"
            license = "Apache-2.0"
            """
        )
    )
    return path


@pytest.mark.parametrize(
    "url",
    [
        "https://huggingface.co/org/repo/resolve/main/f.bin",
        "https://cdn-lfs.hf.co/x",
        "https://github.com/a/b/releases/download/v1/f.zip",
        "https://objects.githubusercontent.com/x",
        "https://zenodo.org/records/1/files/a",
    ],
)
def test_official_hosts_allowed(url):
    assert fetch.host_allowed(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://huggingface.co/x",  # not https
        "https://evilhuggingface.co/x",
        "https://huggingface.co.evil.example/x",
        "https://example.com/x",
        "https://github.com@evil.example/x",
    ],
)
def test_other_hosts_refused(url):
    assert not fetch.host_allowed(url)


def test_manifest_with_bad_host_is_rejected(tmp_path):
    with pytest.raises(fetch.FetchError, match="allowlist"):
        fetch.load_items(manifest(tmp_path, "https://example.com/f"))


def test_manifest_with_bad_checksum_length_is_rejected(tmp_path):
    with pytest.raises(fetch.FetchError, match="64 hex"):
        fetch.load_items(manifest(tmp_path, "https://huggingface.co/f", sha="abc"))


def test_verify_states(tmp_path):
    payload = b"hello"
    sha = hashlib.sha256(payload).hexdigest()
    (item,) = fetch.load_items(manifest(tmp_path, "https://huggingface.co/f", sha, len(payload)))
    assert fetch.verify(item, tmp_path) == "missing"
    dest = tmp_path / item.dest
    dest.parent.mkdir(parents=True)
    dest.write_bytes(payload)
    assert fetch.verify(item, tmp_path) == "ok"
    dest.write_bytes(b"HELLO")
    assert fetch.verify(item, tmp_path) == "corrupt"


# ---- git blob checksums, pinning and the download path ------------------------------------

import io  # noqa: E402

from oculyx.bench import pin_hf  # noqa: E402

HELLO_GIT_SHA1 = "ce013625030ba8dba906f756967f9e9ca394464a"  # `printf 'hello\n' | git hash-object --stdin`


def git_manifest(tmp_path, size=6, sha1=HELLO_GIT_SHA1):
    path = tmp_path / "g.toml"
    path.write_text(
        f'[[item]]\nid = "g"\nkind = "model"\nurl = "https://huggingface.co/x/y/resolve/abc/f.txt"\n'
        f'dest = "m/f.txt"\nsize_bytes = {size}\ngit_sha1 = "{sha1}"\nlicense = "MIT"\n'
    )
    return path


def test_git_blob_checksum_verifies_real_content(tmp_path):
    (item,) = fetch.load_items(git_manifest(tmp_path))
    dest = tmp_path / item.dest
    dest.parent.mkdir(parents=True)
    dest.write_bytes(b"hello\n")
    assert fetch.verify(item, tmp_path) == "ok"
    dest.write_bytes(b"jello\n")
    assert fetch.verify(item, tmp_path) == "corrupt"


def test_entry_needs_exactly_one_checksum(tmp_path):
    path = tmp_path / "bad.toml"
    path.write_text(
        '[[item]]\nid="a"\nkind="model"\nurl="https://huggingface.co/f"\ndest="a"\nsize_bytes=1\n'
        'license="MIT"\n'
    )
    with pytest.raises(fetch.FetchError, match="exactly one"):
        fetch.load_items(path)


class _FakeResponse(io.BytesIO):
    def __init__(self, payload, status):
        super().__init__(payload)
        self.status = status


class _FakeOpener:
    """Serves `payload`, honouring a Range header like a real server unless `ignore_range`."""

    def __init__(self, payload, ignore_range=False):
        self.payload, self.ignore_range = payload, ignore_range
        self.ranges = []

    def open(self, request, timeout=0):
        rng = request.get_header("Range")
        self.ranges.append(rng)
        if rng and not self.ignore_range:
            start = int(rng.split("=")[1].rstrip("-"))
            return _FakeResponse(self.payload[start:], 206)
        return _FakeResponse(self.payload, 200)


def _patch_network(monkeypatch, payload, ignore_range=False):
    opener = _FakeOpener(payload, ignore_range)
    monkeypatch.setattr(fetch.urllib.request, "build_opener", lambda *a: opener)
    return opener


def test_fetch_writes_verified_file(tmp_path, monkeypatch):
    (item,) = fetch.load_items(git_manifest(tmp_path))
    _patch_network(monkeypatch, b"hello\n")
    path = fetch.fetch(item, tmp_path)
    assert path.read_bytes() == b"hello\n"
    assert not path.with_suffix(".txt.part").exists()


def test_fetch_discards_corrupt_download(tmp_path, monkeypatch):
    (item,) = fetch.load_items(git_manifest(tmp_path))
    _patch_network(monkeypatch, b"jello\n")
    with pytest.raises(fetch.FetchError, match="checksum"):
        fetch.fetch(item, tmp_path)
    assert not (tmp_path / item.dest).exists()
    assert not list(tmp_path.rglob("*.part"))


def test_fetch_rejects_wrong_size(tmp_path, monkeypatch):
    (item,) = fetch.load_items(git_manifest(tmp_path))
    _patch_network(monkeypatch, b"hello\nextra")
    with pytest.raises(fetch.FetchError, match="expected 6 bytes"):
        fetch.fetch(item, tmp_path)
    assert not list(tmp_path.rglob("*.part"))


def test_short_download_keeps_part_file_for_resume(tmp_path, monkeypatch):
    (item,) = fetch.load_items(git_manifest(tmp_path))
    _patch_network(monkeypatch, b"hel")
    with pytest.raises(fetch.FetchError, match="resume"):
        fetch.fetch(item, tmp_path)
    assert (tmp_path / "m" / "f.txt.part").read_bytes() == b"hel"


def test_resume_requests_only_the_missing_bytes(tmp_path, monkeypatch):
    (item,) = fetch.load_items(git_manifest(tmp_path))
    part = tmp_path / "m" / "f.txt.part"
    part.parent.mkdir(parents=True)
    part.write_bytes(b"hel")
    opener = _patch_network(monkeypatch, b"hello\n")
    path = fetch.fetch(item, tmp_path)
    assert opener.ranges == ["bytes=3-"]
    assert path.read_bytes() == b"hello\n"


def test_resume_restarts_cleanly_when_server_ignores_range(tmp_path, monkeypatch):
    (item,) = fetch.load_items(git_manifest(tmp_path))
    part = tmp_path / "m" / "f.txt.part"
    part.parent.mkdir(parents=True)
    part.write_bytes(b"hel")
    _patch_network(monkeypatch, b"hello\n", ignore_range=True)
    assert fetch.fetch(item, tmp_path).read_bytes() == b"hello\n"


def test_corrupt_part_file_is_caught_by_checksum(tmp_path, monkeypatch):
    (item,) = fetch.load_items(git_manifest(tmp_path))
    part = tmp_path / "m" / "f.txt.part"
    part.parent.mkdir(parents=True)
    part.write_bytes(b"jel")  # wrong old bytes; the server sends the correct tail
    _patch_network(monkeypatch, b"hello\n")
    with pytest.raises(fetch.FetchError, match="checksum"):
        fetch.fetch(item, tmp_path)
    assert not part.exists()


INFO = {
    "sha": "a" * 40,
    "cardData": {"license": "apache-2.0"},
    "siblings": [
        {"rfilename": "model.safetensors", "size": 10, "blobId": "x", "lfs": {"sha256": "b" * 64}},
        {"rfilename": "config.json", "size": 5, "blobId": "c" * 40},
        {"rfilename": "README.md", "size": 1, "blobId": "d" * 40},
    ],
}


def test_pin_builds_revision_pinned_entries():
    entries = pin_hf.build_entries(
        INFO, "org/repo", "model", ["*.safetensors", "*.json"], "models/repo", "apache-2.0", "repo"
    )
    by_name = {e["id"]: e for e in entries}
    assert set(by_name) == {"repo/model.safetensors", "repo/config.json"}
    big = by_name["repo/model.safetensors"]
    assert big["sha256"] == "b" * 64 and "git_sha1" not in big
    assert big["url"] == f"https://huggingface.co/org/repo/resolve/{'a' * 40}/model.safetensors"
    assert by_name["repo/config.json"]["git_sha1"] == "c" * 40


def test_pin_dataset_url_has_datasets_segment():
    (entry,) = pin_hf.build_entries(
        INFO, "org/ds", "dataset", ["config.json"], "datasets/ds", "apache-2.0", "ds"
    )
    assert "/datasets/org/ds/resolve/" in entry["url"]


def test_pin_refuses_licence_mismatch():
    with pytest.raises(pin_hf.PinError, match="declares licence"):
        pin_hf.build_entries(INFO, "o/r", "model", ["*"], "m", "mit", "r")


def test_pin_refuses_empty_selection():
    with pytest.raises(pin_hf.PinError, match="no files matched"):
        pin_hf.build_entries(INFO, "o/r", "model", ["*.gguf"], "m", "apache-2.0", "r")


def test_pinned_toml_round_trips_through_the_loader(tmp_path):
    entries = pin_hf.build_entries(INFO, "o/r", "model", ["*.json"], "m", "apache-2.0", "r")
    path = tmp_path / "m.toml"
    path.write_text(pin_hf.to_toml(entries))
    (item,) = fetch.load_items(path)
    assert item.git_sha1 == "c" * 40 and item.size_bytes == 5


def test_md5_checksum_verifies(tmp_path):
    import hashlib as h

    payload = b"zenodo file"
    path = tmp_path / "z.toml"
    path.write_text(
        '[[item]]\nid="z"\nkind="dataset"\nurl="https://zenodo.org/api/records/1/files/a/content"\n'
        f'dest="d/a"\nsize_bytes={len(payload)}\nmd5="{h.md5(payload).hexdigest()}"\nlicense="CC-BY-4.0"\n'
    )
    (item,) = fetch.load_items(path)
    dest = tmp_path / item.dest
    dest.parent.mkdir(parents=True)
    dest.write_bytes(payload)
    assert fetch.verify(item, tmp_path) == "ok"
    dest.write_bytes(b"zenodo fil3")
    assert fetch.verify(item, tmp_path) == "corrupt"
