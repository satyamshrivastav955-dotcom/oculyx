import pytest

from oculyx.alerts.policy import next_alert
from oculyx.core.config import AlertsConfig
from oculyx.core.types import Severity
from oculyx.memory.store import AlertRow, IncidentRow

T = 1_800_000_000.0  # the fall began; the rule noticed it 2 s later
CFG = AlertsConfig(wait_for_verdict_s=15, remind_after_s=(60, 300))


def incident(verification="confirmed", outcome="down", up_after=None, seen_for=600.0, review=""):
    return IncidentRow(
        *("i", 1, "fall", 1, 100.0, 102.0, T, verification, outcome),
        *(100.0 + up_after if up_after is not None else None, 100.0 + seen_for),
        *(0.8, "A man falls.", "m", "", "i.jpg", None, review, 0.9),
    )


def alert(kind, at, acknowledged=None):
    return AlertRow(1, "i", kind, 3, "", "", T + at, "sent", 1, "", acknowledged)


def due(i, sent=(), at=3.0):
    return next_alert(i, sent, T + at, CFG)


def test_a_confirmed_fall_is_critical_at_once():
    a = due(incident(seen_for=3))
    assert (a.kind, a.severity) == ("fall", Severity.CRITICAL)
    assert "is still down" in a.body and "agrees" in a.body
    assert "A man falls" not in a.body  # the model's description never leaves the computer


@pytest.mark.parametrize(
    ("verification", "at", "expected"),
    [
        ("pending", 10, None),  # give the vision model a moment
        ("pending", 18, "not finished"),  # but not for ever
        ("unconfirmed", 3, "could not check"),  # a broken model must not silence a fall
        ("rejected", 3, None),
        ("rejected", 600, None),
        ("confirmed", 3700, None),  # history, not an alert
    ],
)
def test_when_the_first_alert_is_raised(verification, at, expected):
    a = due(incident(verification), at=at)
    assert (a is None) if expected is None else (expected in a.body and a.severity == Severity.WARNING)


def test_someone_who_is_already_up_is_not_an_emergency():
    a = due(incident(outcome="recovered", up_after=6.2), at=8)
    assert a.severity == Severity.NOTICE and "upright again after 6 seconds" in a.body
    # The first alert already said so, so there is nothing to add.
    assert due(incident(outcome="recovered", up_after=6.2), [alert("fall", 8)], at=60) is None


def test_reminders_until_someone_responds():
    i, sent = incident(), [alert("fall", 3)]
    assert due(i, sent, at=50) is None
    first = due(i, sent, at=64)
    assert (first.kind, first.severity) == ("still_down", Severity.CRITICAL)
    assert "down for 1 minute." in first.body
    sent = [alert("still_down", 64), *sent]
    assert due(i, sent, at=200) is None and due(i, sent, at=304).kind == "still_down"
    assert due(i, [alert("still_down", 304), *sent], at=5000) is None  # not for ever
    assert due(i, [alert("fall", 3, acknowledged=T + 20)], at=64) is None
    assert due(incident(review="real"), [alert("fall", 3)], at=64) is None  # looked at on the dashboard


def test_reminders_say_what_is_known():
    sent = [alert("fall", 3)]
    assert "not been visible" in due(incident(outcome="lost", seen_for=30), sent, at=64).body
    assert "when last seen" in due(incident(seen_for=30), sent, at=64).body  # monitoring stopped


def test_good_news_follows_an_alert():
    up = due(incident(outcome="recovered", up_after=42), [alert("fall", 3)], at=43)
    assert (up.kind, up.severity) == ("recovered", Severity.INFO) and "42 seconds" in up.body
    done = [alert("recovered", 43), alert("fall", 3)]
    assert due(incident(outcome="recovered", up_after=42), done, at=50) is None


@pytest.mark.parametrize(
    ("i", "who"),
    [(incident("rejected"), "vision model"), (incident(review="false_alarm"), "Someone marked")],
)
def test_a_wrong_alert_is_corrected_once(i, who):
    a = due(i, [alert("fall", 18)], at=20)
    assert a.kind == "corrected" and who in a.body
    assert due(i, [alert("corrected", 20), alert("fall", 18)], at=400) is None


def test_a_person_who_already_reviewed_it_is_not_alerted():
    assert due(incident("rejected", review="real")) is None
