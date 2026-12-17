import json

import pytest

from oculyx.bench.schema import LABEL_SCHEMA, LabelError, load_label_file, load_suite


def write(tmp_path, **overrides):
    doc = {
        "schema": LABEL_SCHEMA,
        "clip": "a.mp4",
        "fps": 30,
        "duration_s": 20.0,
        "camera_id": "cam1",
        "events": [{"label": "fall", "start_s": 5.0, "end_s": 9.0}],
    }
    doc.update(overrides)
    (tmp_path / "a.mp4").write_bytes(b"x")
    path = tmp_path / "a.json"
    path.write_text(json.dumps(doc))
    return path


def test_valid_label_file(tmp_path):
    rec = load_label_file(write(tmp_path))
    assert rec.clip_id == "a" and rec.events[0].label == "fall"


def test_unknown_label_is_rejected(tmp_path):
    bad = [{"label": "ghost", "start_s": 1, "end_s": 2}]
    with pytest.raises(LabelError, match="unknown label"):
        load_label_file(write(tmp_path, events=bad))


def test_event_outside_clip_is_rejected(tmp_path):
    bad = [{"label": "fall", "start_s": 19, "end_s": 25}]
    with pytest.raises(LabelError, match="outside the clip"):
        load_label_file(write(tmp_path, events=bad))


def test_wrong_schema_is_rejected(tmp_path):
    with pytest.raises(LabelError, match="schema"):
        load_label_file(write(tmp_path, schema="other/9"))


def test_suite_with_missing_media_is_rejected(tmp_path):
    path = write(tmp_path)
    (tmp_path / "a.mp4").unlink()
    assert path.exists()
    with pytest.raises(LabelError, match="missing media"):
        load_suite(tmp_path)


def test_empty_suite_dir_is_rejected(tmp_path):
    with pytest.raises(LabelError):
        load_suite(tmp_path)


def test_clip_id_comes_from_label_file_not_media_name(tmp_path):
    for sub in ("s1", "s2"):
        (tmp_path / sub).mkdir()
        (tmp_path / sub / "01.mp4").write_bytes(b"x")
    for sub in ("s1", "s2"):
        doc = {"schema": LABEL_SCHEMA, "clip": f"{sub}/01.mp4", "fps": 30, "duration_s": 5.0,
               "camera_id": "c", "events": []}  # fmt: skip
        (tmp_path / f"{sub}__01.json").write_text(json.dumps(doc))
    ids = sorted(r.clip_id for r in load_suite(tmp_path))
    assert ids == ["s1__01", "s2__01"]
