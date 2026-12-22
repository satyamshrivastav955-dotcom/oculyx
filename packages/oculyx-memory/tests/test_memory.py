import datetime as dt
import os
from pathlib import Path

import pytest

from oculyx.memory.ask import ask, search_phrase
from oculyx.memory.store import EventStore, Verification

NOW = dt.datetime(2026, 12, 24, 15, 0).timestamp()


@pytest.fixture
def store(tmp_path):
    s = EventStore(tmp_path / "e.db")
    yield s
    s.close()


def fall(store, sid, iid, ts, verdict=Verification.CONFIRMED, text="A man falls near a chair."):
    store.add_incident(sid, iid, kind="fall", person=1, ts_start=ts, ts_detect=ts + 1.5, rule_score=0.8)
    if verdict is not Verification.PENDING:
        store.set_verdict(iid, verdict, model="m", probability=0.9)
        store.set_description(iid, text)


def camera(store, started=NOW - 3600, watched=3600):
    sid = store.start_session("camera 0", True, started)
    store.heartbeat(sid, watched, "complete")
    return sid


def test_empty_store_does_not_claim_nothing_happened(store):
    assert "Nothing has been monitored" in ask(store, "Did anyone fall?", NOW).text


def test_unwatched_time_is_reported_as_unknown(store):
    camera(store)
    assert "cannot say" in ask(store, "Did anyone fall yesterday?", NOW).text


def test_watched_but_no_falls_mentions_possible_misses(store):
    camera(store)
    text = ask(store, "Did anyone fall in the last hour?", NOW).text
    assert "No falls were recorded" in text and "missed" in text and "watched for only" not in text


def test_a_gap_never_passes_for_good_news(store):
    camera(store, NOW - 7200, 1800)
    camera(store, NOW - 3600, 3600)
    text = ask(store, "Did anyone fall in the last 3 hours?", NOW).text
    assert "No falls were recorded" in text and "only 1 h 30 min of these 3 h 0 min" in text
    fall(store, 2, "abc", 600)
    text = ask(store, "Did anyone fall in the last 3 hours?", NOW).text
    assert "1 possible fall (" in text and "only 1 h 30 min of these 3 h 0 min" in text


def test_a_recording_is_not_time_spent_watching(store):
    sid = store.start_session("clip.mp4", False, NOW - 600)
    store.heartbeat(sid, 300, "complete")
    assert "watched for only 0.0 seconds" in ask(store, "Did anyone fall today?", NOW).text


def test_recent_fall_is_cited(store):
    fall(store, camera(store), "abc", 600)
    a = ask(store, "Did anyone fall recently?", NOW)
    assert [r.id for r in a.incidents] == ["abc"]
    assert "- 2026-12-24 14:10:00: person 1 appeared to fall; the vision model agreed" in a.text


def test_how_long_and_recovery(store):
    fall(store, camera(store), "abc", 600)
    assert "Not while" in ask(store, "Did the person get back up?", NOW).text
    store.set_outcome("abc", "recovered", 607.5, 700)
    assert "7.5 seconds" in ask(store, "How long did the person remain on the floor?", NOW).text
    assert ask(store, "Did the person get back up?", NOW).text.startswith("Yes")
    store.set_outcome("abc", "lost", 620, 620)
    assert ask(store, "did they recover?", NOW).text.startswith("Unknown")


def test_before_and_after_split_the_timeline(store):
    sid = camera(store)
    fall(store, sid, "abc", 600)
    store.add_observation(sid, 590, "entered", 1, "Person 1 came into view", None)
    store.add_observation(sid, 600, "fall", 1, "Person 1 appeared to fall", "abc")
    store.add_observation(sid, 607, "recovered", 1, "Person 1 was upright again", "abc")
    before = ask(store, "What happened before the person fell?", NOW).text
    after = ask(store, "What happened after the person fell?", NOW).text
    assert "came into view" in before and "upright again" not in before
    assert "upright again" in after and "came into view" not in after
    # "Before 14:00" and "next to" are about the time and the place, not about what else happened.
    assert ask(store, "What happened before 14:00?", NOW).incidents == []
    assert "Recorded after" not in ask(store, "Did anyone fall next to the bed?", NOW).text


def test_the_latest_fall(store):
    sid = camera(store)
    fall(store, sid, "early", 600)
    fall(store, sid, "late", 1800)
    for q in ("When was the last fall?", "show the most recent one", "how long ago was the latest fall"):
        a = ask(store, q, NOW)
        assert [r.id for r in a.incidents] == ["late"] and "most recent of 2" in a.text


def test_clock_time_selects_the_incident(store):
    sid = camera(store)
    fall(store, sid, "early", 600)
    fall(store, sid, "late", 1800)
    for q in ("Show me the incident around 14:10", "what happened at 2:10 pm"):
        assert [r.id for r in ask(store, q, NOW).incidents] == ["early"]


def test_file_times_are_video_positions(store):
    sid = store.start_session("clip.mp4", False, NOW)
    store.heartbeat(sid, 200, "complete")
    fall(store, sid, "a", 12)
    fall(store, sid, "b", 125)
    assert [r.id for r in ask(store, "Show me the incident around 00:12", NOW).incidents] == ["a"]
    assert [r.id for r in ask(store, "Show me the incident around 2:05", NOW).incidents] == ["b"]
    assert "02:05.0 in clip.mp4" in ask(store, "show the incident at 125 seconds", NOW).text


def test_rejected_falls_are_hidden_but_disclosed(store):
    fall(store, camera(store), "abc", 600, Verification.REJECTED)
    a = ask(store, "Did anyone fall today?", NOW)
    assert not a.incidents and "1 possible fall was dismissed" in a.text
    for q in ("show rejected falls", "any false alarms?", "show what was not a fall today"):
        assert [r.id for r in ask(store, q, NOW).incidents] == ["abc"]


def test_a_persons_review_outranks_the_model(store):
    sid = camera(store)
    fall(store, sid, "a", 600, Verification.REJECTED)
    fall(store, sid, "b", 900)
    store.set_review("a", "real")
    store.set_review("b", "false_alarm")
    a = ask(store, "did anyone fall today?", NOW)
    assert [r.id for r in a.incidents] == ["a"] and "you marked it as a real fall" in a.text


def test_description_search_is_stemmed_and_not_fts_syntax(store):
    sid = camera(store)
    fall(store, sid, "chair", 600)
    fall(store, sid, "stairs", 900, text="A woman slips on the stairs.")
    assert [r.id for r in ask(store, "find chairs", NOW).incidents] == ["chair"]
    assert store.search('chair" OR (') and store.search("***") == []
    a = ask(store, "did anyone fall in the kitchen?", NOW)
    assert 'No description fits "kitchen"' in a.text  # not "no": a description can leave the place out
    assert [r.id for r in a.incidents] == ["stairs", "chair"] and "Only these very words" in a.text


@pytest.mark.parametrize(
    ("question", "phrase"),
    [
        ("Did anyone fall?", ""),
        ("How many times did someone fall?", ""),
        ("What happened?", ""),
        ("is there anything I should know about", ""),
        ("Did anyone fall near the bed?", "bed"),
        ("was somebody on the mattress when it happened", "mattress"),
        ("Show me when someone was drinking water", "drinking water"),
        ("did they fall while getting out of bed", "getting out of bed"),
        ("find the person who landed on their back", "landed on their back"),
        ("did anyone fall backward yesterday", "fall backward yesterday"),
        ("what's the matter", "matter"),
        ("anyone watching TV", "watching tv"),
    ],
)
def test_what_a_question_looks_for(question, phrase):
    assert search_phrase(question) == phrase


def test_search_by_meaning_inside_the_asked_time(store):
    sid = camera(store)
    fall(store, camera(store, NOW - 90_000), "yesterday", 600, text="A man falls out of bed.")
    fall(store, sid, "sofa", 600, text="A man slides off the sofa.")
    fall(store, sid, "bed", 900, text="A woman falls beside the bed.")
    fall(store, sid, "door", 1000, text="A man trips at the door.")
    fall(store, sid, "unread", 1200, Verification.PENDING)
    asked = []

    def judge(phrase, texts):
        asked.append((phrase, texts))
        return [0.6 if "bed" in t else 0.9 if "sofa" in t else 0.1 for t in texts]

    a = ask(store, "Did anyone fall near the furniture in the last hour?", NOW, judge)
    in_that_time = ["A man trips at the door.", "A woman falls beside the bed.", "A man slides off the sofa."]
    assert asked == [("furniture", in_that_time)]
    assert [r.id for r in a.incidents] == ["sofa", "bed"]  # best first
    assert '2 possible falls that fit "furniture" (the last hour)' in a.text
    assert "1 other possible fall did not fit" in a.text
    assert "1 possible fall without a description could not be searched" in a.text
    assert "very words" not in a.text


def test_without_a_judgement_the_words_decide(store):
    fall(store, camera(store), "chair", 600)
    a = ask(store, "falls near the chairs", NOW, lambda phrase, texts: None)
    assert [r.id for r in a.incidents] == ["chair"] and "Only these very words" in a.text


def test_nobody_is_recognised(store):
    fall(store, camera(store), "abc", 600)
    for q in ("Did mum fall today?", "Did Anna fall today?", "is my grandfather ok"):
        a = ask(store, q, NOW)
        assert [r.id for r in a.incidents] == ["abc"] and "No description" not in a.text
    assert "does not recognise who" in ask(store, "Did Anna fall?", NOW).text


def test_restart_keeps_the_incident_and_marks_the_lost_verdict(tmp_path):
    first = EventStore(tmp_path / "e.db")
    sid = first.start_session("camera 0", True, NOW - 100)
    fall(first, sid, "abc", 5, Verification.PENDING)
    first.close()
    again = EventStore(tmp_path / "e.db")
    assert again.recover() == 1
    assert again.incidents()[0].verification == Verification.UNCONFIRMED
    assert again.session(sid).status == "interrupted"
    again.close()


def test_purge_removes_old_rows_and_files_only(store, tmp_path):
    old, new = camera(store, NOW - 40 * 86400), camera(store)
    fall(store, old, "old", 5)
    fall(store, new, "new", 5)
    for n in ("old.jpg", "new.jpg"):
        (tmp_path / n).write_bytes(b"x")
        store.set_evidence(n[:3], n, None)
    assert store.purge(NOW - 30 * 86400, tmp_path) == 1
    assert [r.id for r in store.incidents()] == ["new"]
    assert not (tmp_path / "old.jpg").exists() and (tmp_path / "new.jpg").exists()
    assert [r.id for r in store.search("chair")] == ["new"]
    assert [s.id for s in store.sessions()] == [new]


def test_purge_also_removes_old_copies_and_is_not_stopped_by_one_open_file(store, tmp_path, monkeypatch):
    sid = camera(store, NOW - 40 * 86400)
    for n in ("open", "shut"):
        fall(store, sid, n, 5)
        (tmp_path / f"{n}.jpg").write_bytes(b"x")
        store.set_evidence(n, f"{n}.jpg", None)
    for n, age in (("e.db.v1.bak", 40), ("e.db.v2.bak", 5)):
        (tmp_path / n).write_bytes(b"x")
        os.utime(tmp_path / n, (NOW - age * 86400,) * 2)
    unlink = Path.unlink

    def busy(path, missing_ok=False):
        if path.name == "open.jpg":
            raise PermissionError("in use by another program")
        unlink(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", busy)
    assert store.purge(NOW - 30 * 86400, tmp_path) == 1
    assert [r.id for r in store.incidents()] == ["open"]  # kept with its file, for the next try
    assert [p.name for p in tmp_path.glob("*.bak")] == ["e.db.v2.bak"]


def test_purge_reaches_into_a_session_that_is_still_running(store, tmp_path):
    sid = store.start_session("camera 0", True, NOW - 60 * 86400)
    store.heartbeat(sid, 60 * 86400)
    fall(store, sid, "old", 100)
    fall(store, sid, "new", 59 * 86400)
    store.add_observation(sid, 90, "entered", 1, "Person 1 came into view", None)
    store.add_observation(sid, 59 * 86400, "entered", 1, "Person 1 came into view", None)
    orphan, other = tmp_path / "0123456789ab.webm", tmp_path / "holiday.jpg"
    for f in (orphan, other):
        f.write_bytes(b"x")
        os.utime(f, (NOW - 50 * 86400,) * 2)
    assert store.purge(NOW - 30 * 86400, tmp_path) == 1
    assert [r.id for r in store.incidents()] == ["new"] and store.sessions()[0].status == "running"
    assert len(store.observations(sid, 0, 1e9)) == 1
    assert not orphan.exists() and other.exists()  # only files that Oculyx names itself
