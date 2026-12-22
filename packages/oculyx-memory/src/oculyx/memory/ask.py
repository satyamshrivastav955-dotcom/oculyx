"""Answers questions about saved incidents.

The answer is put together from database rows and never written by a language model, so it cannot state
an event that was not recorded. A question is read in three steps:

1. When: "last night" or "at 14:05" becomes a time filter in the database (oculyx.memory.when).
2. What is asked: how long, before, after, whether they got up, the latest one, or simply which.
3. Which ones: whatever else the question says ("near the bed") is compared with the description of each
   incident in that time, by meaning if the vision model is loaded, otherwise by words.

An answer never lets a gap pass for good news. It says that nothing was *recorded*, for how long nobody
watched, and how many incidents a search left out.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from oculyx.memory.store import EventStore, IncidentRow, SessionRow, Verification
from oculyx.memory.when import Scope, parse_when, span, stamp

CONTEXT_S = 60.0  # how far before and after an incident counts as its context
LISTED = 20
SEARCHED = 200  # descriptions per question, about three seconds for the vision model
MATCH_FROM = 0.5
SMALL_GAP, SMALL_GAP_S = 0.05, 10.0  # a stop this short is not worth a sentence

# For each description, the probability that it fits what is searched for; None if that cannot be judged.
Judge = Callable[[str, Sequence[str]], Sequence[float] | None]

_FELL = r"(?:f[ae]ll\w*|slip\w*|trip\w*|collaps\w*|incident|event|that|this|it|happened)"
_BEFORE = rf"\bl(?:ed|eading) up\b|\bbefore\b(?=(?:\W+\w+){{0,3}}\W+{_FELL}\b|\W*$)"
_AFTER = rf"\b(?:afterwards?|next(?! to)|then)\b|\bafter\b(?=(?:\W+\w+){{0,3}}\W+{_FELL}\b|\W*$)"
_GOT_UP = r"\b(?:g[eo]t|gets|stand|stood|back)(?: back)? up\b|\brecover|\bstill (?:down|on)\b|\bok(?:ay)?\b"
_REJECTED = r"\b(?:reject\w*|dismiss\w*|false alarms?|not a fall)\b"
_PEOPLE = (
    r"\b(?:mum|mom|mother|dad|father|gran|granny|grandma|grandmother|grandpa|grandfather|wife|husband|son|"
    r"daughter)\b"
)
_NAME = r"(?<=[a-z,] )[A-Z][a-z]+\b"
# Words of a question that do not say what to look for.
_FILLER = set(
    """
    what when where who whom whose which why how much many long often number
    did do does done was were is are am be been being has have had can could will would should may might must
    didn wasn isn hasn weren any anyone anybody someone somebody one everyone everybody nobody person people
    i me my we us our you your he him his she her they them their it its this that these those there here
    show find search look see list tell give get let know check happen happens happened happening occur
    occurred record recorded save saved detect detected notice noticed incident incidents event events moment
    moments accident accidents emergency problem time times recording recordings camera video clip
    anything something nothing thing else other another fall falls fell fallen falling
    a an the of to in on at for from by with near around about during while and or but if so as than
    all every each some no not yes please again ever still also just only really very more most
    early late now since until before after first last latest newest
    """.split()
)
_SMALL = _FILLER | set("up down out off over into onto onto away back".split())


@dataclass(frozen=True)
class Answer:
    text: str
    incidents: list[IncidentRow] = field(default_factory=list)


def ask(store: EventStore, question: str, now: float, judge: Judge | None = None) -> Answer:
    sessions = store.sessions()
    if not sessions:
        return Answer("Nothing has been monitored yet, so there is nothing to search.")
    scope, rest = parse_when(question, sessions, now)
    found = store.incidents(wall=scope.wall, ts=scope.ts, session_id=scope.session_id, limit=-1)
    rejected = [r for r in found if r.dismissed]
    if wants_rejected := bool(re.search(_REJECTED, rest, re.IGNORECASE)):
        rest = re.sub(_REJECTED, " ", rest, flags=re.IGNORECASE)
    kept = rejected if wants_rejected else [r for r in found if not r.dismissed]
    if not kept:
        return _nothing(scope, sessions, rejected, wants_rejected)

    for pattern, say in (
        (r"\bhow long\b(?! ago)", lambda r: f"The person was {outcome(r)}."),
        (_BEFORE, lambda r: _context(store, r, before=True)),
        (_GOT_UP, _recovered),
        (_AFTER, lambda r: _context(store, r, before=False)),
        (r"\b(?:last|latest|newest|most recent)\b", lambda _: "The latest possible fall:"),
    ):
        if re.search(pattern, rest, re.IGNORECASE):
            r, count = kept[0], len(kept)
            note = f"(The most recent of {count} possible falls, {scope.label}.)\n" if count > 1 else ""
            return Answer(f"{note}{say(r)}\n- {summary(store, r)}", [r])

    phrase, notes = search_phrase(re.sub(f"{_PEOPLE}|{_NAME}", " ", rest)), []
    if re.search(f"{_PEOPLE}|{_NAME}", rest):
        notes.append("Oculyx does not recognise who a person is, so this is about anyone it saw.")
    rows, head = kept, _count(len(kept))
    if phrase:
        rows, others, how = _search(store, kept, phrase, judge)
        head = f'{_count(len(rows))} that fit{"s" if len(rows) == 1 else ""} "{phrase}"'
        if not rows:
            rows, head = kept, f'No description fits "{phrase}". Every possible fall'
        elif others:
            notes.append(f"{_count(others, 'other ')} did not fit, and a search can miss some.")
        notes += how
    if rejected and not wants_rejected:
        notes.append(f"{len(rejected)} more {_was(len(rejected))} dismissed as a false alarm.")
    if len(rows) > LISTED:
        notes.insert(0, f"(Showing {LISTED} of {len(rows)}.)")
    notes += _unwatched(scope, sessions)
    lines = [f"{head} ({scope.label}):", *(f"- {summary(store, r)}" for r in rows[:LISTED]), *notes]
    return Answer("\n".join(lines), rows[:LISTED])


def search_phrase(text: str) -> str:
    """What a question looks for: "did anyone fall near the bed?" is about "bed"."""
    words, last = re.findall(r"\w+", text.lower()), ""
    while words and (words[0] in _FILLER or len(words[0]) == 1):
        last = words.pop(0)
    while words and (words[-1] in _FILLER or len(words[-1]) == 1):
        words.pop()
    # "Backward" alone says nothing, and the vision model would find it everywhere.
    return " ".join([last, *words] if words and re.match("f[ae]ll", last) else words)


def search_words(phrase: str) -> list[str]:
    """The words of a phrase that are worth searching for by themselves."""
    return [w for w in phrase.split() if w not in _SMALL and len(w) > 1]


def _search(
    store: EventStore, rows: list[IncidentRow], phrase: str, judge: Judge | None
) -> tuple[list[IncidentRow], int, list[str]]:
    """The incidents whose description fits, best first, how many did not fit, and what the reader should
    know about it."""
    described = [r for r in rows if r.description]
    newest, notes = described[:SEARCHED], []
    if missing := len(rows) - len(described):
        notes.append(f"{_count(missing)} without a description could not be searched.")
    chances = judge(phrase, [r.description for r in newest]) if judge and newest else None
    if chances is None:
        rank = {r.id: n for n, r in enumerate(store.search(" ".join(search_words(phrase)), limit=-1))}
        if newest:
            notes.append(
                "Only these very words were searched for. Other wordings are found as well while the vision "
                "model is loaded."
            )
        fits = sorted((r for r in described if r.id in rank), key=lambda r: rank[r.id])
        return fits, len(described) - len(fits), notes
    if len(described) > SEARCHED:
        notes.append(f"Only the {SEARCHED} newest were searched.")
    likely = [(p, r) for p, r in zip(chances, newest, strict=True) if p >= MATCH_FROM]
    fits = [r for _, r in sorted(likely, key=lambda x: -x[0])]
    return fits, len(newest) - len(fits), notes


def _nothing(
    scope: Scope, sessions: Iterable[SessionRow], rejected: list[IncidentRow], wants_rejected: bool
) -> Answer:
    if scope.wall and not any(
        s.started <= scope.wall[1] and s.started + s.watched_s >= scope.wall[0] for s in sessions
    ):
        return Answer(f"Nothing was being watched in that time ({scope.label}), so I cannot say.")
    what = "false alarms" if wants_rejected else "falls"
    lines = [f"No {what} were recorded ({scope.label}). A fall that was missed would not appear here."]
    if rejected:
        n = len(rejected)
        lines.append(f"{_count(n)} {_was(n)} dismissed as a false alarm. Ask for false alarms to see them.")
    return Answer("\n".join(lines + _unwatched(scope, sessions)))


def _unwatched(scope: Scope, sessions: Iterable[SessionRow]) -> list[str]:
    """How much of the time was watched, unless it was nearly all of it."""
    if scope.wall is None:
        return []
    lo, hi = scope.wall
    watched = sum(max(0.0, min(s.started + s.watched_s, hi) - max(s.started, lo)) for s in sessions if s.live)
    if hi - lo - watched <= max(SMALL_GAP * (hi - lo), SMALL_GAP_S):
        return []
    return [f"A camera was watched for only {span(watched)} of these {span(hi - lo)}."]


def _count(n: int, which: str = "") -> str:
    return f"{n} {which}possible fall{'' if n == 1 else 's'}"


def _was(n: int) -> str:
    return "was" if n == 1 else "were"


def verdict(r: IncidentRow) -> str:
    if r.review:
        return "you marked it as a " + ("real fall" if r.review == "real" else "false alarm")
    return {
        Verification.CONFIRMED: "the vision model agreed it was a fall",
        Verification.REJECTED: "the vision model judged it was not a fall",
        Verification.PENDING: "not checked by the vision model yet",
    }.get(Verification(r.verification), f"unconfirmed ({r.note or 'no clear verdict'})")


def outcome(r: IncidentRow) -> str:
    down = r.last_seen_ts - r.ts_start
    if r.outcome == "recovered" and r.outcome_ts is not None:
        return f"upright again after {span(r.outcome_ts - r.ts_start)}"
    if r.outcome == "lost":
        return f"still down when last seen, {span(down)} after the fall began; then lost from view"
    return f"still down when last seen, {span(down)} after the fall began"


def summary(store: EventStore, r: IncidentRow) -> str:
    said = f' Description: "{r.description}"' if r.description else ""
    when = stamp(store.session(r.session_id), r.ts_start)
    return f"{when}: person {r.person} appeared to fall; {verdict(r)}; {outcome(r)}.{said}"


def _recovered(r: IncidentRow) -> str:
    if r.outcome == "recovered":
        return f"Yes, the person was {outcome(r)}."
    if r.outcome == "lost":
        return "Unknown. They were down and then no longer visible."
    return "Not while they were being watched."


def _context(store: EventStore, r: IncidentRow, before: bool) -> str:
    session = store.session(r.session_id)
    lo, hi = (r.ts_start - CONTEXT_S, r.ts_start) if before else (r.ts_start, r.ts_start + CONTEXT_S)
    if not before and r.outcome_ts is not None:
        hi = max(hi, r.outcome_ts)
    rows = store.observations(r.session_id, lo, hi)
    rows = [o for o in rows if not (o.kind == "fall" and o.incident_id == r.id)]
    side = "before" if before else "after"
    if not rows:
        return f"Nothing else was recorded in the {CONTEXT_S:.0f} seconds {side} the fall."
    lines = [f"  {stamp(session, o.ts)}: {o.text}" for o in rows]
    return f"Recorded {side} the fall:\n" + "\n".join(lines)
