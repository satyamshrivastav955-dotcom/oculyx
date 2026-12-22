import json

import pytest

from oculyx.app import doctor as module
from oculyx.app.cli import main
from oculyx.app.doctor import Check, conclusion

ALL = ("AI software", "Graphics card", "Person detector", "Vision model")


@pytest.mark.parametrize(
    ("missing", "ready", "says"),
    [
        ((), True, "live camera and to check falls"),
        (("Vision model",), True, "stays unconfirmed"),
        (("Graphics card", "Vision model"), True, "recorded videos"),
        (("Person detector",), False, "Not ready"),
        (ALL, False, "Not ready"),
    ],
)
def test_the_conclusion_says_what_this_computer_can_do(missing, ready, says):
    can, text = conclusion({name: name not in missing for name in ALL})
    assert can is ready and says in text


def test_missing_files_come_with_the_command_that_gets_them(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(module, "_software", lambda: Check("AI software", True, "installed"))
    monkeypatch.setattr(module, "_graphics", lambda: Check("Graphics card", True, "works"))
    cfg = tmp_path / "c.toml"
    cfg.write_text(f"[storage]\nmodels_dir = '{tmp_path.as_posix()}'\n", encoding="utf-8")
    assert main(["--config", str(cfg), "doctor"]) == 1
    out = capsys.readouterr().out
    assert "fetch rfdetr/nano --yes" in out and "fetch Qwen/Qwen3-VL-2B-Instruct/ --yes" in out
    assert "ok  Saving clips" in out
    for name in ("rfdetr/rf-detr-nano.pth", "qwen3-vl-2b-hf/model.safetensors"):
        (tmp_path / name).parent.mkdir()
        (tmp_path / name).write_bytes(b"x")
    assert main(["--config", str(cfg), "doctor", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ready"] and report["computer"]["cpu_threads"] > 0
