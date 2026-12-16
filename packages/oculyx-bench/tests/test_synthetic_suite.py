"""End-to-end: generate clips, run a system, compute metrics, apply the gate."""

import json
from pathlib import Path

import numpy as np
import pytest

from oculyx.bench import gate, synthetic
from oculyx.bench.cli import main
from oculyx.bench.runner import run_suite
from oculyx.bench.schema import load_suite
from oculyx.bench.systems import NullSystem, ToyEventBaseline

REPO = Path(__file__).resolve().parents[3]
BASELINE = REPO / "bench" / "baselines" / "synthetic__toy-bgsub.json"


@pytest.fixture(scope="module")
def suite(tmp_path_factory):
    directory = tmp_path_factory.mktemp("synthetic")
    synthetic.generate(directory, seed=0)
    return load_suite(directory)


def test_generation_is_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    synthetic.generate(a, seed=3, only=("fall",))
    synthetic.generate(b, seed=3, only=("fall",))
    for f in sorted(a.glob("*.npz")):
        with np.load(f) as x, np.load(b / f.name) as y:
            assert np.array_equal(x["frames"], y["frames"])


def test_different_seed_changes_clips(tmp_path):
    synthetic.generate(tmp_path / "a", seed=1, only=("fall",))
    synthetic.generate(tmp_path / "b", seed=2, only=("fall",))
    one = (tmp_path / "a" / "syn_fall_0.json").read_text()
    two = (tmp_path / "b" / "syn_fall_0.json").read_text()
    assert one != two


def test_null_system_finds_nothing(suite):
    r = run_suite("synthetic", suite, NullSystem())
    assert r["metrics"]["overall"]["tp"] == 0
    assert r["metrics"]["overall"]["recall"] == 0.0
    assert r["metrics"]["overall"]["fp"] == 0


def test_toy_baseline_runs_and_is_gated(suite):
    r = run_suite("synthetic", suite, ToyEventBaseline())
    assert r["metrics"]["clips"] == len(suite)
    assert gate.check(r, BASELINE) == [], json.dumps(r["metrics"]["overall"], indent=1)


def test_gate_fails_when_metrics_collapse(suite):
    r = run_suite("synthetic", suite, NullSystem())
    r["system"] = "toy-bgsub"  # pretend, to reach the metric comparison
    failures = gate.check(r, BASELINE)
    assert failures and any("recall" in f for f in failures)


def test_cli_run_with_gate_returns_zero(tmp_path, capsys):
    code = main(
        [
            "run",
            "--data",
            str(tmp_path / "data"),
            "--results",
            str(tmp_path / "results"),
            "--baseline",
            str(BASELINE),
        ]
    )
    assert code == 0
    assert "gate: passed" in capsys.readouterr().out
    assert (tmp_path / "results" / "synthetic__toy-bgsub.json").exists()
