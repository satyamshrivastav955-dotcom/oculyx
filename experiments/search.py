"""Can saved moments be found again by describing them, and which way of searching finds them best?

The vision model describes one moment of every development clip, as it does in the product. The dataset's
authors described the same clips in their own words, so their text decides which clips a question is about.
Every question is asked twice: in plain words that the descriptions may contain, and paraphrased. As in the
product, words that do not say what to look for ("did anyone fall near the") are taken off first.

  words    what the store does by itself: any word of the question, after stemming
  meaning  the vision model reads each description and says whether it matches the question
  loosely  the same without telling it to answer no if the description does not say so

No description says who somebody is, so a search for a name should find nothing. That is counted too.

    python experiments/search.py describe   # about 10 minutes on the GPU, once
    python experiments/search.py search     # about 4 minutes on the GPU

Texts and judgements are cached in data/cache/search/. The questions were written before any description
had been read.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import tempfile
import time
from pathlib import Path

from verification import moments

from oculyx.bench.cli import filter_clips, rule_system
from oculyx.bench.runner import environment
from oculyx.bench.schema import load_suite
from oculyx.core.config import OculyxConfig
from oculyx.core.types import EventCandidate, EventKind
from oculyx.memory.ask import MATCH_FROM, search_phrase, search_words
from oculyx.memory.store import EventStore
from oculyx.perceive.source import video_frames
from oculyx.reason import transformers_reasoner
from oculyx.reason.prompts import DESCRIBE
from oculyx.reason.transformers_reasoner import whole_sentences
from oculyx.reason.views import ViewConfig

CACHE = Path("data/cache/search")
RECORD = Path("bench/records/search-dev.json")
AUTHORS = Path("data/suites/gmdcsa24/media")

PROMPTS = {
    "one sentence": (
        "In one short sentence, describe what the person in these frames is doing. "
        "Do not guess who the person is."
    ),
    "with objects": (
        "In one or two short sentences, say what the person does from the first frame to the last, and name "
        "the furniture and objects near them or in their hands. Do not guess who the person is."
    ),
    "before and after": DESCRIBE,
}

# topic, what the authors wrote about such clips, the question in plain words, the question paraphrased
QUESTIONS = [
    ("chair", r"chair", "chair", "someone on a seat"),
    ("bed", r"\bbed\b", "bed", "on the mattress"),
    ("drinking", r"drink|water bottle", "drinking water", "sipping a beverage"),
    ("reading", r"read|newspaper|pages of a book", "reading a book", "looking through a magazine"),
    ("phone", r"phone", "mobile phone", "making a call"),
    ("eating", r"\beat|biscuit", "eating", "having a snack"),
    ("exercise", r"exercis|yoga", "exercise", "doing a workout"),
    ("writing", r"writ", "writing in a notebook", "taking notes"),
    ("window", r"window|curtain", "window or curtain", "drawing the drapes"),
    ("picking up", r"pick", "picking something up", "bending down to get an object"),
    ("fall", r"fall", "someone fell", "collapsed to the ground"),
    ("backward fall", r"backward", "fell backward", "landed on their back"),
    ("forward fall", r"fall\w* \(?forward|forward fall", "fell forward", "landed on their face"),
    ("clothes", r"hang", "hanging a shirt", "putting clothes away"),
    ("sleeping", r"sleep", "sleeping", "taking a nap"),
    ("walking", r"walk", "walking", "strolling through the room"),
]


NAMES = ["anna", "peter", "grandma"]
SHIPPED = "before and after"


def authors_texts() -> dict[str, str]:
    """What the dataset's authors wrote about each clip, by clip id."""
    out = {}
    for path in AUTHORS.glob("Subject */*.csv"):
        with path.open(encoding="utf-8-sig", newline="") as fh:
            for row in list(csv.reader(fh))[1:]:
                if row and row[0].strip():
                    folder, number = path.parent.name.replace(" ", "_"), row[0].removesuffix(".mp4")
                    out[f"{folder}__{path.stem}__{number}"] = " ".join(row[1:]).lower()
    return out


def development_moments() -> list[dict]:
    clips = filter_clips(load_suite(Path("data/suites/gmdcsa24")), [], ["subject=4"])
    return moments(clips, rule_system())


def load_model():
    cfg = OculyxConfig()
    view = ViewConfig(frames=cfg.vision.frames)
    return transformers_reasoner.TransformersReasoner(precision=cfg.vision.precision, view=view)


def describe(chosen: list[dict]) -> None:
    """Every prompt continues the same conversation, right after the verdict, as in the product."""
    camera, model = OculyxConfig().camera, load_model()
    texts: dict[str, list[dict]] = {name: [] for name in PROMPTS}
    for n, m in enumerate(chosen, 1):
        frames = video_frames(Path(m["path"]), "x", target_fps=camera.fps, max_side=camera.max_side)
        clip = [f for f in frames if m["lo"] <= f.ts <= m["hi"]]
        cand = EventCandidate("x", EventKind.FALL, m["start"], m["detect"], 1.0, {"region": m["region"]})
        verdict = model.assess(cand, clip)
        context = model._context
        seen = context[3].get_seq_length()

        def ask(prompt: str, context=context, seen=seen, clip=clip) -> tuple[str, float]:
            transformers_reasoner.DESCRIBE = prompt
            model._context = context
            start = time.perf_counter()
            text = model.describe(clip)
            took = time.perf_counter() - start
            context[3].crop(seen - context[3].get_seq_length())  # forget the question and its answer
            return text, took

        for name, prompt in PROMPTS.items():
            text, took = ask(prompt)
            texts[name].append(
                {"clip": m["clip"], "p": verdict.probability, "text": text, "s": round(took, 2)}
            )
        if n == 1 and ask(PROMPTS["one sentence"])[0] != texts["one sentence"][0]["text"]:
            raise RuntimeError("the conversation was not restored between two questions")
        if n % 20 == 0:
            print(f"{n} of {len(chosen)}", flush=True)
    model.close()
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / "descriptions.json").write_text(json.dumps(texts, indent=1), encoding="utf-8")


def by_words(texts: list[str], phrase: str) -> list[int]:
    """The product's own word search, best match first."""
    with tempfile.TemporaryDirectory() as folder:
        store = EventStore(Path(folder) / "e.db")
        sid = store.start_session("x", False, 0.0)
        for i, text in enumerate(texts):
            store.add_incident(sid, str(i), kind="fall", person=1, ts_start=i, ts_detect=i, rule_score=1.0)
            store.set_description(str(i), text)
        found = [int(r.id) for r in store.search(" ".join(search_words(phrase)) or phrase)]
        store.close()
    return found


def score(found: list[int], relevant: set[int]) -> dict:
    right = len(relevant.intersection(found))
    precision = right / len(found) if found else 0.0
    recall = right / len(relevant)
    first = [i in relevant for i in found[:5]]
    return {
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if right else 0.0,
        "right_in_first_5": sum(first) / 5,
    }


def search(chosen: list[dict]) -> None:
    env, truth = environment(), authors_texts()
    described = json.loads((CACHE / "descriptions.json").read_text(encoding="utf-8"))
    relevant = {
        topic: {i for i, m in enumerate(chosen) if re.search(pattern, truth[m["clip"]])}
        for topic, pattern, *_ in QUESTIONS
    }
    model, strict = load_model(), transformers_reasoner.MATCH
    loose = strict.replace("If the description does not say so, the answer is no. ", "")
    runs, names = [], {}
    for prompt, rows in described.items():
        texts = [whole_sentences(r["text"]) for r in rows]
        for method in ("words", "meaning", "loosely") if prompt == SHIPPED else ("words", "meaning"):
            transformers_reasoner.MATCH = loose if method == "loosely" else strict
            if method != "words" and prompt == SHIPPED:
                names[method] = {n: sum(p >= MATCH_FROM for p in model.matches(n, texts)) for n in NAMES}
            for form in ("plain", "paraphrased"):
                scores, took = [], []
                for topic, _, plain, other in QUESTIONS:
                    question = plain if form == "plain" else other
                    phrase = search_phrase(question) or question  # "someone fell" is all there is to it
                    if method == "words":
                        found = by_words(texts, phrase)
                    else:
                        start = time.perf_counter()
                        p = model.matches(phrase, texts)
                        took.append(time.perf_counter() - start)
                        found = sorted((i for i, v in enumerate(p) if v >= MATCH_FROM), key=lambda i: -p[i])
                    scores.append({"topic": topic, "found": len(found), **score(found, relevant[topic])})
                run = {
                    "description": prompt,
                    "method": method,
                    "question": form,
                    **{k: statistics.mean(s[k] for s in scores) for k in list(scores[0])[2:]},
                    "seconds_per_question": round(statistics.median(took), 2) if took else None,
                    "topics": [
                        {k: round(v, 2) if isinstance(v, float) else v for k, v in s.items()} for s in scores
                    ],
                }
                runs.append(run)
                print(
                    f"{prompt:18} {method:9} {form:12} precision {run['precision']:.2f}  recall "
                    f"{run['recall']:.2f}  F1 {run['f1']:.2f}  first five {run['right_in_first_5']:.2f}",
                    flush=True,
                )
    model.close()
    print("found by name:", names)
    record = {
        "schema": "oculyx.search/1",
        "suite": "gmdcsa24[!subject=4]",
        "env": env,
        "moments": len(chosen),
        "questions": [
            {"topic": t, "relevant": len(relevant[t]), "plain": a, "paraphrased": b}
            for t, _, a, b in QUESTIONS
        ],
        "description_s": {
            name: round(statistics.median(r["s"] for r in rows), 2) for name, rows in described.items()
        },
        "names": names,
        "runs": runs,
    }
    text = re.sub(r"\n {4,}", " ", json.dumps(record, indent=1))
    RECORD.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"record: {RECORD}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("part", choices=["describe", "search"])
    args = parser.parse_args()
    chosen = development_moments()
    describe(chosen) if args.part == "describe" else search(chosen)


if __name__ == "__main__":
    main()
