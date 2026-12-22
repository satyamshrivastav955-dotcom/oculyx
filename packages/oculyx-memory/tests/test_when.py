import datetime as dt

import pytest

from oculyx.memory.store import SessionRow
from oculyx.memory.when import parse_when, span

NOW = dt.datetime(2026, 12, 24, 15, 0)  # a Thursday
CAMERA = SessionRow(1, True, "camera 0", 0.0, 0.0, "running")
VIDEO = SessionRow(2, False, "clip.mp4", 0.0, 0.0, "complete")


def understood(question, now=NOW, sessions=(CAMERA,)):
    scope, rest = parse_when(question, list(sessions), now.timestamp())
    if scope.wall is None:
        return None, " ".join(rest.split())
    return " - ".join(f"{dt.datetime.fromtimestamp(t):%d %H:%M}" for t in scope.wall), " ".join(rest.split())


@pytest.mark.parametrize(
    ("question", "expected", "rest"),
    [
        ("did anyone fall in the last 3 hours?", "24 12:00 - 24 15:00", "did anyone fall ?"),
        ("falls in the last three hours", "24 12:00 - 24 15:00", "falls"),
        ("falls during the past week", "17 15:00 - 24 15:00", "falls"),
        ("any falls this week", "21 00:00 - 24 15:00", "any falls"),
        ("any falls this month", "01 00:00 - 24 15:00", "any falls"),
        ("did anyone fall today", "24 00:00 - 24 15:00", "did anyone fall"),
        ("Did Anna fall yesterday?", "23 00:00 - 24 00:00", "Did Anna fall ?"),
        ("did anyone fall since yesterday", "23 00:00 - 24 15:00", "did anyone fall"),
        ("falls on Monday", "21 00:00 - 22 00:00", "falls"),
        ("falls on Thursday", "24 00:00 - 24 15:00", "falls"),
        ("falls last Thursday", "17 00:00 - 18 00:00", "falls"),
        ("falls on 2026-12-20", "20 00:00 - 21 00:00", "falls"),
        ("falls on the 20th of December", "20 00:00 - 21 00:00", "falls"),
        ("falls on Dec 20", "20 00:00 - 21 00:00", "falls"),
        ("falls two days ago", "22 00:00 - 23 00:00", "falls"),
        ("who fell an hour ago", "24 13:45 - 24 14:15", "who fell"),
        ("did anyone fall last night?", "23 21:00 - 24 06:00", "did anyone fall ?"),
        ("falls overnight", "23 21:00 - 24 06:00", "falls"),
        ("falls on Monday night", "21 21:00 - 22 06:00", "falls"),
        ("falls this morning", "24 05:00 - 24 12:00", "falls"),
        ("falls yesterday evening", "23 18:00 - 23 23:00", "falls"),
        ("falls in the evening", "23 18:00 - 23 23:00", "falls"),  # today's has not begun
        ("falls this afternoon", "24 12:00 - 24 15:00", "falls"),
        ("falls after midnight", "24 00:00 - 24 15:00", "falls"),
        ("falls before midnight last night", "23 21:00 - 24 00:00", "falls"),
        ("falls since 9 am", "24 09:00 - 24 15:00", "falls"),
        ("falls after nine o'clock yesterday", "23 09:00 - 24 00:00", "falls"),
        ("falls before 8:30", "24 00:00 - 24 08:30", "falls"),
        ("falls between 10 pm and 2 am", "23 22:00 - 24 02:00", "falls"),
        ("falls between 11 and 1 pm", "24 11:00 - 24 13:00", "falls"),
        ("falls yesterday from two to four pm", "23 14:00 - 23 16:00", "falls"),
        ("the fall at 14:10", "24 14:09 - 24 14:11", "the fall"),
        ("the fall at 2:10 p.m.", "24 14:09 - 24 14:11", "the fall"),
        ("the fall at 23:15", "23 23:14 - 23 23:16", "the fall"),  # the most recent one
        ("the fall at 9:30 in the evening", "23 21:29 - 23 21:31", "the fall"),
        ("the fall around 3 last night", "24 02:59 - 24 03:01", "the fall"),
        ("the fall yesterday around noon", "23 11:59 - 23 12:01", "the fall"),
    ],
)
def test_words_become_a_time_and_leave_the_question(question, expected, rest):
    assert understood(question) == (expected, rest)


@pytest.mark.parametrize(
    "question",
    [
        "what happened after the person fell?",
        "did they get up after 5 minutes?",
        "after 10 minutes were they still down",
        "how many of the 3 people fell",
        "when was the last fall",
        "the second fall",
        "was one person near the bed at the time",
        "maybe 5 people",
    ],
)
def test_other_numbers_and_words_are_not_times(question):
    assert understood(question) == (None, question)


@pytest.mark.parametrize(
    ("hour", "question", "expected"),
    [
        (2, "last night", "23 21:00 - 24 02:00"),  # still going on
        (22, "last night", "23 21:00 - 24 06:00"),
        (22, "at night", "24 21:00 - 24 22:00"),
        (19, "tonight", "24 18:00 - 24 19:00"),
        (2, "tonight", "23 18:00 - 24 02:00"),
        (1, "between 10 pm and 2 am", "23 22:00 - 24 01:00"),
    ],
)
def test_the_night_depends_on_the_time_of_asking(hour, question, expected):
    assert understood(question, NOW.replace(hour=hour))[0] == expected


def test_a_date_belongs_to_the_past():
    assert understood("on 25 December") == ("25 00:00 - 26 00:00", "")
    assert parse_when("on 25 December", [CAMERA], NOW.timestamp())[0].label == "Thursday 2025-12-25"


@pytest.mark.parametrize(
    "question",
    [
        "on 2026-13-45",
        "on 0001-01-01",
        "on 9999-12-31",
        "999999999 days ago",
        "99999999999 hours ago",
        "at 99:99",
    ],
)
def test_an_impossible_time_is_ignored(question):
    assert parse_when(question, [CAMERA], NOW.timestamp())[0].label == "all recordings"


def test_in_a_recording_a_time_is_a_position():
    def position(question):
        scope, _ = parse_when(question, [VIDEO, CAMERA], NOW.timestamp())
        return scope.ts, scope.session_id

    assert position("show the fall at 1:23") == ((73, 93), 2)
    assert position("around 0:05") == ((0, 15), 2)
    assert position("at 125.5 seconds") == ((115.5, 135.5), 2)
    assert position("at 1:02:03") == ((3713, 3733), 2)
    for clock in ("at 1:23 pm", "yesterday at 1:23", "last night", "since 9 am"):
        assert position(clock) == (None, None)


def test_labels_name_the_exact_time():
    def label(question):
        return parse_when(question, [CAMERA], NOW.timestamp())[0].label

    assert label("last night") == "2026-12-23 21:00 to 2026-12-24 06:00"
    assert label("yesterday evening") == "2026-12-23 18:00 to 23:00"
    assert label("this week") == "since 2026-12-21 00:00"
    assert label("on Monday") == "Monday 2026-12-21"
    assert label("last week") == "the last 7 days"
    assert (label("today"), label("yesterday"), label("the falls")) == (
        "today",
        "yesterday",
        "all recordings",
    )


def test_durations_are_readable():
    assert [span(s) for s in (7.5, 65, 3 * 3600 + 5 * 60)] == ["7.5 seconds", "1 min 5 s", "3 h 5 min"]
