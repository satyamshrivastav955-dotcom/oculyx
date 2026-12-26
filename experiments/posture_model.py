"""A small network that says from three seconds of body movement whether somebody is falling.

    python experiments/posture_model.py cv       for each design person, networks that never saw them
    python experiments/posture_model.py fit      the networks for the product, trained on all design people

Trained with the dataset authors' own statement whether a clip shows a fall (CC-BY-4.0), never with the
moments from OmniFall, whose licence forbids commercial use. Those only measure.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from posture import POSTURE, UNSEEN, clips
from torch import nn

from oculyx.bench.cli import rule_system, settings_from
from oculyx.bench.rule_system import Rows
from oculyx.bench.schema import ClipRecord
from oculyx.core.power import full_speed
from oculyx.perceive.rules.posture import WEIGHTS, PostureNet
from oculyx.perceive.tracking import IoUTracker

STEPS, STEP_S = 30, 0.1
FOLDS = 5
HIPS, FLIP = (11, 12), [0, 2, 1, 4, 3, 6, 5, 8, 7, 10, 9, 12, 11, 14, 13, 16, 15]


@dataclass
class Person:
    """One person's way through a clip."""

    ts: np.ndarray
    box: np.ndarray
    points: np.ndarray  # (n, 17, 2) in pixels
    sure: np.ndarray


def people(seen: Rows) -> list[Person]:
    tracker, found = IoUTracker(), dict[int, list[tuple[float, int]]]()
    everybody = [d for _, dets in seen for d in dets]
    boxes = np.array([d.box for d in everybody], np.float32).reshape(-1, 4)
    points = np.array([d.points for d in everybody], np.float32).reshape(-1, 17, 3)
    start = 0
    for t, dets in seen:
        rows = {d.box: start + j for j, d in enumerate(dets)}
        for tr in tracker.update(dets, t):
            j = rows.get(tr.detection.box)
            if j is not None:
                found.setdefault(tr.track_id, []).append((t, j))
        start += len(dets)
    # Somebody lost in the middle of a fall comes back as another track near by.
    joined: list[list[tuple[float, int]]] = []
    for rows_ in sorted(found.values(), key=lambda r: r[0][0]):
        first_t, first = rows_[0]
        for old in joined:
            last_t, last = old[-1]
            a, b = boxes[last], boxes[first]
            size = max(a[2] - a[0], a[3] - a[1], b[2] - b[0], b[3] - b[1], 1.0)
            gap = math.hypot((a[0] + a[2] - b[0] - b[2]) / 2, (a[1] + a[3] - b[1] - b[3]) / 2) / size
            if 0 < first_t - last_t <= 2.0 and gap <= 1.0:
                old += rows_
                break
        else:
            joined.append(list(rows_))
    out = []
    for rows_ in joined:
        if len(rows_) >= 5:
            idx = [j for _, j in rows_]
            out.append(
                Person(np.array([t for t, _ in rows_]), boxes[idx], points[idx][..., :2], points[idx][..., 2])
            )
    return out


def windows(p: Person) -> tuple[np.ndarray, np.ndarray]:
    """For each moment the last three seconds, wherever and however large somebody is in the picture."""
    grid = np.arange(STEPS - 1, -1, -1) * STEP_S
    want = p.ts[:, None] - grid[None]
    near = np.clip(np.searchsorted(p.ts, want), 1, max(1, len(p.ts) - 1))
    near = np.where(np.abs(p.ts[near - 1] - want) <= np.abs(p.ts[near] - want), near - 1, near)
    seen = np.abs(p.ts[near] - want) <= 0.06
    points, sure, box = p.points[near], p.sure[near] * seen[..., None], p.box[near]
    size = np.maximum(box[..., 2] - box[..., 0], box[..., 3] - box[..., 1])
    size = np.where(seen, size, 0).max(1)[:, None, None, None]
    hip = points[:, :, list(HIPS)].mean(2, keepdims=True)
    first = np.argmax(seen, 1)
    origin = hip[np.arange(len(hip)), first][:, None]
    where = (points - origin) / size * seen[..., None, None]
    x = np.concatenate([where.reshape(len(where), STEPS, 34), sure], -1).astype(np.float32)
    return x, p.ts


class Net(nn.Module):
    def __init__(self, width: int = 48) -> None:
        super().__init__()
        self.body = nn.Sequential(
            *self._layer(85, width, 1), nn.Dropout(0.3), *self._layer(width, width, 2), nn.Dropout(0.3),
            *self._layer(width, width, 2),
        )  # fmt: skip
        self.head = nn.Sequential(nn.Dropout(0.3), nn.Linear(2 * width, 1))

    @staticmethod
    def _layer(a: int, b: int, stride: int) -> list[nn.Module]:
        return [nn.Conv1d(a, b, 5, padding=2, stride=stride), nn.BatchNorm1d(b), nn.ReLU()]

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        where, sure = x[..., :34], x[..., 34:]
        hip = (where[..., 22:24] + where[..., 24:26]) / 2
        posture = (where.unflatten(-1, (17, 2)) - hip.unsqueeze(-2)).flatten(-2)
        h = self.body(torch.cat([where, posture, sure], -1).transpose(1, 2))
        out: torch.Tensor = self.head(torch.cat([h.amax(2), h[..., -1]], 1)).squeeze(1)
        return out


def vary(x: torch.Tensor, rng: torch.Generator) -> torch.Tensor:
    """Other cameras and bodies: mirrored, tilted, another height and width, uncertain points."""
    n = len(x)
    where, sure = x[..., :34].unflatten(-1, (17, 2)).clone(), x[..., 34:].clone()
    if torch.rand(1, generator=rng) < 0.5:
        where, sure = where[..., FLIP, :] * torch.tensor([-1.0, 1.0]), sure[..., FLIP]
    a, k = (torch.rand(1, generator=rng) - 0.5) * 0.7, 0.8 + 0.4 * torch.rand(2, generator=rng)
    turn = torch.stack([torch.cat([a.cos(), -a.sin()]), torch.cat([a.sin(), a.cos()])])
    where = where @ turn * k + 0.015 * torch.randn(where.shape, generator=rng)
    if torch.rand(1, generator=rng) < 0.3:  # the beginning was not seen
        cut = int(torch.randint(1, 18, (1,), generator=rng))
        where[:, :cut], sure[:, :cut] = 0, 0
    return torch.cat([where.reshape(n, STEPS, 34), sure], -1)


@dataclass
class Item:
    suite: str
    clip: ClipRecord
    person: str
    fall: bool
    x: list[torch.Tensor]
    ts: list[np.ndarray]


def load(group: str) -> list[Item]:
    out, system = [], rule_system(settings_from(POSTURE))
    for suite, cs in clips(group).items():
        for c in cs:
            ws = [windows(p) for p in people(system.seen(c).rows)]
            who = c.conditions.get("person") or c.conditions.get("recording") or c.conditions["subject"]
            x, ts = [torch.from_numpy(w) for w, _ in ws], [t for _, t in ws]
            fall = "fall" in c.clip_id.lower()  # the authors' own word, from the name of the file
            out.append(Item(suite, c, f"{suite}-{who}", fall, x, ts))
    return out


def _wrong(score: torch.Tensor, fall: bool) -> torch.Tensor:
    """A clip of a fall has a fall somewhere; any other clip has none anywhere, so its worst moments count."""
    if fall:
        return nn.functional.softplus(-score.topk(min(3, len(score))).values).mean()
    return nn.functional.softplus(score).topk(max(len(score) // 4, min(3, len(score)))).values.mean()


def train(items: list[Item], epochs: int = 40, seed: int = 0) -> Net:
    torch.manual_seed(seed)
    rng = torch.Generator().manual_seed(seed)
    net = Net()
    data = [(torch.cat(i.x), i.fall) for i in items if i.x]
    opt = torch.optim.AdamW(net.parameters(), lr=2e-3, weight_decay=0.02)
    steps = epochs * math.ceil(len(data) / 24)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, 4e-3, total_steps=steps)
    for _ in range(epochs):
        order = torch.randperm(len(data), generator=rng).tolist()
        for b in range(0, len(order), 24):
            xs, falls = [], []
            for i in order[b : b + 24]:
                x, fall = data[i]
                pick = torch.randperm(len(x), generator=rng)[:48]
                xs.append(vary(x[pick], rng))
                falls.append(fall)
            score = net(torch.cat(xs)).split([len(x) for x in xs])
            loss = torch.stack([_wrong(s, f) for s, f in zip(score, falls, strict=True)]).mean()
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
            plan.step()
    return net.eval()


def _fold(job: tuple[int, int]) -> dict[str, str]:
    """Networks trained without a fifth of the people, and the clips of those people."""
    k, seeds = job
    torch.set_num_threads(2)
    full_speed()
    items = load("design")
    names = sorted({i.person for i in items}, key=lambda n: (-sum(i.fall for i in items if i.person == n), n))
    left_out = {n for j, n in enumerate(names) if j % FOLDS == k}
    know = [i for i in items if i.person not in left_out]
    file = UNSEEN / f"fold-{k}.json"
    export([train(know, seed=s) for s in range(seeds)], file, len(names) - len(left_out), len(know))
    return {i.clip.clip_id: file.name for i in items if i.person in left_out}


def cross_validate(seeds: int) -> Path:
    UNSEEN.mkdir(parents=True, exist_ok=True)
    out: dict[str, str] = {}
    with ProcessPoolExecutor(FOLDS) as pool:
        for part in pool.map(_fold, [(k, seeds) for k in range(FOLDS)]):
            out |= part
    if set(out) != {c.clip_id for cs in clips("design").values() for c in cs}:
        raise RuntimeError("not everybody was left out exactly once")
    file = UNSEEN / "folds.json"
    file.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    return file


def _packed(t: torch.Tensor) -> dict[str, object]:
    a = t.detach().numpy().astype("<f4")
    return {"shape": list(a.shape), "data": base64.b64encode(a.tobytes()).decode()}


def export(nets: list[Net], file: Path, people_: int, clips_: int) -> None:
    """For the product, which needs no PyTorch for it. Normalisation is folded into the weights."""
    out = []
    for net in nets:
        convs = [m for m in net.body if isinstance(m, nn.Conv1d)]
        norms = [m for m in net.body if isinstance(m, nn.BatchNorm1d)]
        packed = {}
        for i, (c, b) in enumerate(zip(convs, norms, strict=True)):
            assert b.running_var is not None and b.running_mean is not None and c.bias is not None
            k = b.weight / torch.sqrt(b.running_var + b.eps)
            packed[f"conv{i}"] = _packed(c.weight * k[:, None, None])
            packed[f"bias{i}"] = _packed((c.bias - b.running_mean) * k + b.bias)
        last = net.head[1]
        assert isinstance(last, nn.Linear)
        packed |= {"head": _packed(last.weight[0]), "head_bias": _packed(last.bias)}
        out.append(packed)
    doc = {
        "name": "posture-v1",
        "trained_on": f"{clips_} clips of {people_} people from CAUCAFall, GMDCSA24 and HARE (all CC-BY-4.0)",
        "networks": out,
    }
    file.write_text(json.dumps(doc) + "\n", encoding="utf-8", newline="\n")


def fit(seeds: int) -> Path:
    items = load("design")
    jobs = [(items, s) for s in range(seeds)]
    with ProcessPoolExecutor(seeds) as pool:
        nets = list(pool.map(_one_of, jobs))
    export(nets, WEIGHTS, len({i.person for i in items}), len(items))
    x = torch.cat([torch.cat(i.x) for i in items[::40] if i.x])[::25]
    product = PostureNet(WEIGHTS)
    with torch.inference_mode():
        here = torch.stack([n(x) for n in nets]).mean(0).sigmoid().numpy()
    apart = max(abs(product.score(w) - h) for w, h in zip(x.numpy(), here, strict=True))
    print(f"{len(items)} clips; numpy and PyTorch differ by at most {apart:.1e} in {len(x)} moments")
    return WEIGHTS


def _one_of(job: tuple[list[Item], int]) -> Net:
    torch.set_num_threads(3)
    full_speed()
    return train(job[0], seed=job[1])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("what", choices=["cv", "fit"])
    parser.add_argument("--seeds", type=int, default=3, help="networks whose average is taken")
    args = parser.parse_args()
    print(cross_validate(args.seeds) if args.what == "cv" else fit(args.seeds))


if __name__ == "__main__":
    main()
