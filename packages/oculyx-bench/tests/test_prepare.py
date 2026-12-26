import json
import zipfile
from pathlib import Path

import cv2
import numpy as np
import pytest

from oculyx.bench import prepare
from oculyx.bench.cli import main
from oculyx.bench.schema import load_suite

HEADER = "path,label,start,end,subject,cam,dataset\n"


def video(path, frames=30):
    out = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"mp4v"), 10, (64, 48))
    for i in range(frames):
        out.write(np.full((48, 64, 3), i, np.uint8))
    out.release()


@pytest.fixture
def data(tmp_path):
    labels = tmp_path / "datasets" / "omnifall" / "labels"
    labels.mkdir(parents=True)
    rows = "Subject_1/ADL/01,4,0.0,2.0,1,1,GMDCSA24\nSubject_1/Fall/01,0,0.0,1.0,1,1,GMDCSA24\n"
    rows += "Subject_1/Fall/01,1,1.0,9.5,1,1,GMDCSA24\n"
    (labels / "GMDCSA24.csv").write_text(HEADER + rows)
    (tmp_path / "datasets" / "gmdcsa24").mkdir()
    video(tmp_path / "v.mp4")
    with zipfile.ZipFile(tmp_path / "datasets" / "gmdcsa24" / "GMDCSA24-v2.0.zip", "w") as z:
        for name in ("Subject 1/ADL/01.mp4", "Subject 1/Fall/01.mp4", "../../outside.mp4", "LICENSE"):
            z.write(tmp_path / "v.mp4", f"top/{name}")
        z.writestr("top/Subject 1/Fall.csv", "File Name,Description\n01.mp4,falls\n")
    return tmp_path


def test_an_archive_becomes_a_suite(data, capsys):
    assert main(["prepare", "gmdcsa24", "--data", str(data)]) == 0
    assert "2 clips with 1 falls" in capsys.readouterr().out
    everyday, fall = load_suite(data / "suites" / "gmdcsa24")
    assert (everyday.clip_id, fall.clip_id) == ("Subject_1__ADL__01", "Subject_1__Fall__01")
    assert everyday.events == () and fall.conditions["subject"] == 1
    assert (fall.events[0].start_s, fall.events[0].end_s) == (1.0, 3.0)  # the video ends before the label
    files = {p.name for p in data.rglob("*") if p.is_file()}
    assert "outside.mp4" not in files and "LICENSE" not in files and "Fall.csv" in files


def test_preparing_again_keeps_complete_videos_and_repairs_broken_ones(data):
    main(["prepare", "gmdcsa24", "--data", str(data)])
    media = data / "suites" / "gmdcsa24" / "media" / "Subject 1"
    kept, broken = media / "ADL" / "01.mp4", media / "Fall" / "01.mp4"
    before = kept.stat().st_mtime_ns
    broken.write_bytes(b"interrupted")
    assert main(["prepare", "gmdcsa24", "--data", str(data)]) == 0
    assert kept.stat().st_mtime_ns == before and broken.read_bytes() == kept.read_bytes()


def test_missing_videos_are_reported_with_the_command_that_gets_them(data, capsys):
    (data / "datasets" / "omnifall" / "labels" / "caucafall.csv").write_text(
        HEADER + "adl/HopS1,9,0,9,1,1,caucafall\n"
    )
    assert main(["prepare", "caucafall", "--data", str(data)]) == 1
    error = capsys.readouterr().err
    assert "HopS1.avi" in error and "fetch caucafall/" in error
    assert json.dumps(list((data / "suites").glob("*"))) == "[]"


def test_clips_of_one_action_become_a_suite_without_moments(tmp_path, capsys):
    header = "rel_path,file,class,split,participant\n"
    files = {
        "FALL/1.mp4-2.mp4": "Fall,test,P01",
        "NGU/1.mp4-3.mp4": "NGU,val,",
        "WALK/9.mp4": "WALK,train,P02",
    }
    (tmp_path / "datasets" / "hare").mkdir(parents=True)
    (tmp_path / "datasets" / "hare" / "hare_day_split.csv").write_text(
        header + "".join(f"HARE/DAY/{f},{f.split('/')[1]},{rest}\n" for f, rest in files.items())
    )
    assert main(["prepare", "hare", "--data", str(tmp_path)]) == 1
    assert "fetch hare/ --yes" in capsys.readouterr().err
    for f in list(files)[:2]:  # the third belongs to the part that is not used
        target = tmp_path / "suites" / "hare" / "media" / "HARE" / "DAY" / f
        target.parent.mkdir(parents=True)
        video(target)
    assert main(["prepare", "hare", "--data", str(tmp_path)]) == 0
    fall, other = load_suite(tmp_path / "suites" / "hare")
    assert (fall.events[0].start_s, fall.events[0].end_s) == (0.0, 3.0) and other.events == ()
    assert fall.conditions["person"] == "P01" and fall.conditions["recording"] == "1"
    assert other.conditions["shows"] == "NGU" and other.conditions["person"] == ""


@pytest.mark.parametrize(
    ("file", "recording"),
    [
        ("0713 (4)(10).mp4", "0713 (4)"),
        ("0612-10.mp4", "0612"),
        ("0711 (1)-20.mp4", "0711 (1)"),
        ("D2_1 (16).mp4", "D2_1"),
        ("fl_23_02_2025_18_58_12_00000000160000000.mp4", "00000000160000000"),
        ("00000000159000000.mp4-24.mp4", "00000000159000000"),
    ],
)
def test_clips_of_one_recording_belong_together(file, recording):
    assert prepare._recording(file) == recording


def test_the_pinned_clips_are_the_ones_that_are_prepared():
    """Only the authors' "val" and "test" parts may be used; the rest is kept for later tests."""
    listing = Path(__file__).resolve().parents[3] / "bench" / "hare-clips.sha256"
    names = [r.split("  ")[1] for r in listing.read_text(encoding="utf-8").splitlines() if r[0] != "#"]
    assert len(names) == len(set(names)) == 1216
    assert sum("/FALL/" in n for n in names) == 266 and all(n.startswith("HARE/DAY/") for n in names)
