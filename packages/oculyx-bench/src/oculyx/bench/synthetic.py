"""Deterministic synthetic clips with ground truth.

These exist to exercise the harness and gate regressions in CI. They are NOT evidence
about real-world accuracy, and no README or site claim may cite them as such.

Every clip starts with 2 s of empty scene. Positives:
  intrusion  a person-shaped rectangle walks in and out
  fall       a person walks in (an intrusion), stops, then collapses to horizontal
  fire       a flickering orange region appears
Hard negatives: a global brightness step, a tiny moving blob (pet-sized), sensor noise only.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from oculyx.bench.schema import LABEL_SCHEMA

W, H, FPS, SECONDS = 128, 96, 10, 20
BACKGROUND = 90  # grey level
PERSON_BGR = (40, 30, 30)
Scene = tuple[np.ndarray, list[tuple[str, float, float]]]  # pictures, and (label, start, end) events


def _empty_scene(rng: np.random.Generator) -> np.ndarray:
    n = FPS * SECONDS
    base = np.full((n, H, W, 3), BACKGROUND, dtype=np.float32)
    base += np.linspace(0, 20, W, dtype=np.float32)[None, None, :, None]  # horizontal gradient
    base += 2.0 * rng.standard_normal(base.shape, dtype=np.float32)
    return base


def _rect(frames: np.ndarray, i: int, x: int, y: int, w: int, h: int, bgr: tuple[int, ...]) -> None:
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + w), min(H, y + h)
    if x1 > x0 and y1 > y0:
        frames[i, y0:y1, x0:x1] = bgr


def _finish(frames: np.ndarray) -> np.ndarray:
    clipped: np.ndarray = np.clip(frames, 0, 255).astype(np.uint8)
    return clipped


def _walk(frames: np.ndarray, t_in: float, t_out: float, y: int = 60) -> None:
    """Person 10x30 crossing left to right between t_in and t_out."""
    for i in range(int(t_in * FPS), min(len(frames), int(t_out * FPS))):
        frac = (i / FPS - t_in) / (t_out - t_in)
        _rect(frames, i, int(-10 + frac * (W + 10)), y, 10, 30, PERSON_BGR)


def make_empty(rng: np.random.Generator) -> Scene:
    return _finish(_empty_scene(rng)), []


def make_light_change(rng: np.random.Generator) -> Scene:
    f = _empty_scene(rng)
    f[9 * FPS : 15 * FPS] += 35  # global step up, then back
    return _finish(f), []


def make_pet(rng: np.random.Generator) -> Scene:
    f = _empty_scene(rng)
    for i in range(5 * FPS, 18 * FPS):
        x = int(10 + (i - 5 * FPS) * 1.1) % (W - 6)
        _rect(f, i, x, 84, 4, 4, (60, 60, 60))
    return _finish(f), []


def make_intrusion(rng: np.random.Generator) -> Scene:
    f = _empty_scene(rng)
    t_in = float(rng.uniform(3.0, 6.0))
    t_out = t_in + float(rng.uniform(6.0, 9.0))
    _walk(f, t_in, t_out)
    return _finish(f), [("intrusion", t_in, t_out)]


def make_fall(rng: np.random.Generator) -> Scene:
    f = _empty_scene(rng)
    t_in = float(rng.uniform(3.0, 4.0))
    t_stop = t_in + 4.0
    x_stop = 60
    for i in range(int(t_in * FPS), len(f)):
        t = i / FPS
        if t < t_stop:
            frac = (t - t_in) / (t_stop - t_in)
            _rect(f, i, int(-10 + frac * (x_stop + 10)), 60, 10, 30, PERSON_BGR)
    t_fall = t_stop + float(rng.uniform(2.0, 4.0))
    for i in range(int(t_stop * FPS), len(f)):
        t = i / FPS
        if t < t_fall:
            _rect(f, i, x_stop, 60, 10, 30, PERSON_BGR)  # standing still
        else:
            _rect(f, i, x_stop - 10, 80, 30, 10, PERSON_BGR)  # lying down
    return _finish(f), [("intrusion", t_in, t_in + 3.0), ("fall", t_fall, t_fall + 4.0)]


def make_fire(rng: np.random.Generator) -> Scene:
    f = _empty_scene(rng)
    t_fire = float(rng.uniform(7.0, 11.0))
    x, y = int(rng.integers(20, 100)), int(rng.integers(30, 70))
    for i in range(int(t_fire * FPS), len(f)):
        flicker = int(rng.integers(-15, 16))
        _rect(f, i, x, y, 22, 22, (30, 120 + flicker, 245))
    return _finish(f), [("fire", t_fire, SECONDS)]


SCENES = {
    "empty": make_empty,
    "light_change": make_light_change,
    "pet": make_pet,
    "intrusion": make_intrusion,
    "fall": make_fall,
    "fire": make_fire,
}
VARIANTS_PER_SCENE = 3


def generate(out_dir: Path, seed: int = 0, only: tuple[str, ...] | None = None) -> list[Path]:
    """Write clips and label files to `out_dir`. Same seed, same bytes of pixel data."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for s_idx, (name, maker) in enumerate(SCENES.items()):
        if only is not None and name not in only:
            continue
        for v in range(VARIANTS_PER_SCENE):
            rng = np.random.default_rng([seed, s_idx, v])
            frames, events = maker(rng)
            clip_id = f"syn_{name}_{v}"
            np.savez(out_dir / f"{clip_id}.npz", frames=frames, fps=np.float32(FPS))
            labels = {
                "schema": LABEL_SCHEMA,
                "clip": f"{clip_id}.npz",
                "fps": FPS,
                "duration_s": SECONDS,
                "camera_id": f"syn_cam_{s_idx}",
                "conditions": {"synthetic": True, "scene": name},
                "events": [
                    {"label": lb, "start_s": round(a, 2), "end_s": round(min(b, SECONDS), 2)}
                    for lb, a, b in events
                ],
            }
            label_path = out_dir / f"{clip_id}.json"
            label_path.write_text(json.dumps(labels, indent=2) + "\n", encoding="utf-8")
            written.append(label_path)
    return written
