"""Times, from words and into words: "last night", "on Monday after 9 pm", "at 1:23" in a video.

The words of a question that were understood as a time are taken out of it, so what is left says what to
look for. Such words can often be read in two ways ("last week"), so every result has a label with the
time that was really used.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from oculyx.memory.store import SessionRow

NEAR_S = 60.0  # "at 14:05" means within a minute of it,
NEAR_VIDEO_S = 10.0  # in a recording within ten seconds,
NEAR_AGO = 0.25  # and "two hours ago" between one and a half and two and a half
DAY = dt.timedelta(days=1)

_NUMBERS = {
    word: n
    for n, word in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)
}
_UNITS = {"sec": (1, "second"), "min": (60, "minute"), "hour": (3600, "hour"), "day": (86400, "day")}
_WEEKDAYS = {
    word: n for n, word in enumerate("monday tuesday wednesday thursday friday saturday sunday".split())
}
_MONTHS = {word: n for n, word in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
# In hours from midnight; more than 24 is on the next day.
_PARTS = {"morning": (5, 12), "afternoon": (12, 18), "evening": (18, 23), "night": (21, 30)}
_PARTS |= {"overnight": (21, 30), "tonight": (18, 30)}

_COUNT = rf"(\d+|{'|'.join(_NUMBERS)})"
_UNIT = r"(sec|min|hour|day|week)(?:ond|ute)?s?"
_LAST = rf"\b(?:(?:in|during|within|over) )?(?:the )?(?:last|past) (?:{_COUNT} )?{_UNIT}\b"
_AGO = rf"\b(?:(?:about|around) )?(?:{_COUNT}|an?) {_UNIT} ago\b"
_MONTH = rf"({'|'.join(_MONTHS)})(?:uary|ruary|ch|il|e|y|ust|t|tember|ober|ember)?"
_NTH = r"(\d{1,2})(?:st|nd|rd|th)?"
_DATE = rf"\b(?:on )?(?:the )?(?:(\d{{4}})-(\d\d)-(\d\d)|{_NTH}(?: of)? {_MONTH}|{_MONTH} {_NTH})\b"
_PART = (
    r"\b(?:(last|this) |(?:(?:in|at|during|over|on) )?(?:the )?)?(morning|afternoon|evening|night)\b"
    r"|\b(tonight|overnight)\b"
)
# Hour, minute, second, "a" or "p", o'clock.
_TIME = (
    rf"(\d{{1,2}}|{'|'.join(_NUMBERS)})(?::(\d{{2}}))?(?::(\d{{2}}))?"
    r"(?: ?([ap])\.?m\b\.?|( o'?clock\b))?(?![\w:])"
)
_NOT_A_COUNT = rf"(?! (?:{_UNIT}|times|s|m|h)\b)"  # "after 10 minutes" is not ten o'clock
_BETWEEN = rf"\b(?:between|from) {_TIME} (?:and|to|till|until) {_TIME}{_NOT_A_COUNT}"
_AT = rf"\b(?:(since|after|from|before|until|till|by) )?(?:(at|around|about|near) )?{_TIME}{_NOT_A_COUNT}"


@dataclass(frozen=True)
class Scope:
    """Which incidents a question is about."""

    label: str = "all recordings"
    wall: tuple[float, float] | None = None
    ts: tuple[float, float] | None = None
    session_id: int | None = None


def stamp(session: SessionRow, ts: float) -> str:
    """Clock time for a camera, position in the video for a file."""
    if session.live:
        return dt.datetime.fromtimestamp(session.started + ts).strftime("%Y-%m-%d %H:%M:%S")
    minutes, seconds = divmod(max(ts, 0.0), 60)
    return f"{int(minutes):02d}:{seconds:04.1f} in {session.source}"


def span(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f} seconds"
    minutes, rest = divmod(round(seconds), 60)
    if minutes < 60:
        return f"{minutes} min {rest} s"
    return f"{minutes // 60} h {minutes % 60} min"


class _Words:
    """A question that loses the words that have been understood."""

    def __init__(self, text: str) -> None:
        text = re.sub(r"\bmidnight\b", "12 am", " ".join(text.split()), flags=re.IGNORECASE)
        self.left = re.sub(r"\b(?:noon|midday)\b", "12 pm", text, flags=re.IGNORECASE)

    def take(
        self, pattern: str, wanted: Callable[[re.Match[str]], object] = lambda _: True
    ) -> re.Match[str] | None:
        m = next((m for m in re.finditer(pattern, self.left, re.IGNORECASE) if wanted(m)), None)
        if m:
            self.left = f"{self.left[: m.start()]} {self.left[m.end() :]}"
        return m


def parse_when(question: str, sessions: Sequence[SessionRow], now: float) -> tuple[Scope, str]:
    """The time a question is about, and the question without the words that said so."""
    words = _Words(question)
    today = dt.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        scope = _relative(words, now, today)
        if scope is None:
            day, part = _day(words, today), words.take(_PART)
            latest = sessions[0] if sessions else None
            if latest and not latest.live and day is None and part is None:
                scope = _in_recording(words, latest)
            scope = scope or _calendar(words, now, today, day, part)
    except (ValueError, OverflowError, OSError):  # no such date, or a year that no computer clock knows
        scope = None
    return scope or Scope(), words.left


def _number(text: str) -> int:
    return int(text) if text.isdigit() else _NUMBERS[text.lower()]


def _relative(words: _Words, now: float, today: dt.datetime) -> Scope | None:
    if m := words.take(_LAST):
        n, unit = _number(m[1] or "1"), m[2].lower()
        if unit == "week":
            n, unit = 7 * n, "day"
        size, name = _UNITS[unit]
        return Scope(f"the last {n} {name}s" if n > 1 else f"the last {name}", (now - n * size, now))
    if words.take(r"(?<!most )\b(?:recent|recently|lately)\b"):
        return Scope("the last 24 hours", (now - 86400, now))
    if m := words.take(r"\b(?:since )?this (week|month)\b"):
        start = today - today.weekday() * DAY if m[1].lower() == "week" else today.replace(day=1)
        return _scope(start, None, now)
    return None


def _day(words: _Words, today: dt.datetime) -> dt.datetime | None:
    if words.take(r"\byesterday\b"):
        return today - DAY
    if words.take(r"\btoday\b"):
        return today
    if m := words.take(rf"\b(?:on )?(?:(last|this) )?({'|'.join(_WEEKDAYS)})\b"):
        back = (today.weekday() - _WEEKDAYS[m[2].lower()]) % 7
        return today - (back or (7 if (m[1] or "").lower() == "last" else 0)) * DAY
    if m := words.take(_DATE):
        month = int(m[2]) if m[2] else _MONTHS[(m[5] or m[6]).lower()]
        day = today.replace(year=int(m[1] or today.year), month=month, day=int(m[3] or m[4] or m[7]))
        return day if m[1] or day <= today else day.replace(year=day.year - 1)
    return None


def _in_recording(words: _Words, session: SessionRow) -> Scope | None:
    if m := words.take(r"\b(?:at|around|about|near) (\d+(?:\.\d+)?) ?(?:s|secs?|seconds?)\b"):
        at = float(m[1])
    elif m := words.take(
        r"\b(?:(?:at|around|about|near) )?(\d{1,3}):(\d{2})(?::(\d{2}))?(?![\d:]| ?[ap]\.?m\b)"
    ):
        a, b = int(m[1]), int(m[2])
        at = a * 3600 + b * 60 + int(m[3]) if m[3] else a * 60 + b
    else:
        return None
    near = max(0.0, at - NEAR_VIDEO_S), at + NEAR_VIDEO_S
    return Scope(f"the moments around {stamp(session, at)}", None, near, session.id)


def _calendar(
    words: _Words, now: float, today: dt.datetime, day: dt.datetime | None, said: re.Match[str] | None
) -> Scope | None:
    if m := words.take(_AGO):
        n, unit = _number(m[1] or "1"), m[2].lower()
        if unit in ("day", "week"):
            day = today - n * (7 if unit == "week" else 1) * DAY
        else:
            ago = n * _UNITS[unit][0]
            lo, hi = (dt.datetime.fromtimestamp(now - ago * (1 + k)) for k in (NEAR_AGO, -NEAR_AGO))
            return _scope(lo, hi, now)
    part = (said[2] or said[3]).lower() if said else ""
    begin, end = (h * DAY / 24 for h in _PARTS.get(part, (0, 24)))
    named = day is not None or bool(part)
    if day is None:
        last = said is not None and (said[1] or "").lower() == "last"
        ahead = (today + begin).timestamp() > now  # it has not begun yet, so the one before is meant
        day = today - DAY if part and (last or ahead) else today
    first, lo, hi = day, day + begin, day + end

    def at(hour: str, minute: str | None, second: str | None, half: str | None) -> dt.datetime | None:
        h, minutes, seconds = _number(hour), int(minute or 0), int(second or 0)
        if half:
            h = h % 12 + (12 if half.lower() == "p" else 0)
        elif part and h <= 12:  # "9:30 in the evening" is 21:30, "two at night" is 02:00
            late = part in ("afternoon", "evening") or (part != "morning" and h % 12 >= 6)
            h = h % 12 + (12 if late else 0)
        if h > 23 or minutes > 59 or seconds > 59:
            return None
        t = first.replace(hour=h, minute=minutes, second=seconds)
        if hi - first > DAY and t + DAY <= hi:
            return t + DAY  # at night, after midnight
        return t - DAY if not named and t.timestamp() > now else t

    if m := words.take(_BETWEEN):
        a, b = at(m[1], m[2], m[3], m[4] or m[9]), at(m[6], m[7], m[8], m[9])
        if a and b and not m[4] and (m[9] or part):
            a = b - ((b - a) % (DAY / 2) or DAY / 2)  # "between 11 and 1 pm" begins in the morning
        if a and b:
            return _scope(a, b if b > a else b + DAY, now)
    # A bare number is a time only next to other words about time: "around 3 last night".
    elif m := words.take(_AT, lambda m: m[4] or m[6] or m[7] or (named and (m[1] or m[2]))):
        t, how = at(m[3], m[4], m[5], m[6]), (m[1] or "").lower()
        if t and how in ("since", "after", "from"):
            return _scope(t, hi if named and how != "since" else None, now)
        if t and how:
            midnight = (t - DAY / 24 / 60).replace(hour=0, minute=0)
            return _scope(lo if named else midnight, t, now)
        if t:
            near = t.timestamp() - NEAR_S, t.timestamp() + NEAR_S
            return Scope(f"the minutes around {t:%Y-%m-%d %H:%M}", near)
    if not named:
        return None
    if words.take(r"\bsince\b"):
        return _scope(lo, None, now)
    if part:
        return _scope(lo, hi, now)
    label = {today: "today", today - DAY: "yesterday"}.get(day, f"{day:%A %Y-%m-%d}")
    return Scope(label, (lo.timestamp(), max(lo.timestamp(), min(hi.timestamp(), now))))


def _scope(lo: dt.datetime, hi: dt.datetime | None, now: float) -> Scope:
    if hi is None or lo.timestamp() < now <= hi.timestamp():
        return Scope(f"since {lo:%Y-%m-%d %H:%M}", (lo.timestamp(), now))
    until = "%H:%M" if hi.date() == lo.date() else "%Y-%m-%d %H:%M"
    return Scope(f"{lo:%Y-%m-%d %H:%M} to {hi:{until}}", (lo.timestamp(), hi.timestamp()))
