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
