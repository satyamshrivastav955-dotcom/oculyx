import time

import pytest

from oculyx.alerts.manager import MAX_ATTEMPTS, AlertManager
from oculyx.alerts.push import DeliveryError
from oculyx.core.config import AlertsConfig
from oculyx.memory.store import EventStore, Verification

T = 1_800_000_000.0


class Clock:
    t = T

    def __call__(self):
        return self.t


class Phone:
    def __init__(self, wants_picture=False):
        self.wants_picture, self.got, self.fail = wants_picture, [], None

    def send(self, alert, picture):
        if self.fail:
            raise self.fail
        self.got.append((alert.kind, picture))


@pytest.fixture
def store(tmp_path):
    s = EventStore(tmp_path / "e.db")
    yield s
    s.close()


def fall(store, live=True, verdict=Verification.CONFIRMED, iid="abc"):
    sid = store.start_session("camera 0", live, T - 100)
    store.add_incident(sid, iid, kind="fall", person=1, ts_start=100, ts_detect=102, rule_score=0.8)
    store.set_verdict(iid, verdict)


def manager(store, tmp_path, phone=None, clock=None):
    return AlertManager(store, AlertsConfig(), tmp_path, phone, now=clock or Clock())


def test_from_fall_to_recovery_each_alert_is_sent_once(store, tmp_path):
    phone, clock = Phone(), Clock()
    m = manager(store, tmp_path, phone, clock)
    fall(store)
    for at in (3, 4, 30, 64, 65, 70):
        clock.t = T + at
        if at == 70:
            store.set_outcome("abc", "recovered", 168, 170)
        m.decide()
        assert m.deliver() is None
    assert [k for k, _ in phone.got] == ["fall", "still_down", "recovered"]
    assert {a.delivery for a in store.alerts()} == {"sent"}


def test_recorded_videos_do_not_raise_alerts(store, tmp_path):
    fall(store, live=False)
    m = manager(store, tmp_path)
    m.decide()
    assert store.alerts() == []


def test_without_a_phone_alerts_stay_on_the_dashboard(store, tmp_path):
    fall(store)
    m = manager(store, tmp_path)
    m.decide()
    assert m.deliver() is None and [a.delivery for a in store.alerts()] == ["local"]


def test_a_crash_between_raising_and_sending_only_delays_the_push(store, tmp_path):
    fall(store)
    phone = Phone()
    manager(store, tmp_path, phone).decide()  # the process dies here
    manager(store, tmp_path, phone).deliver()
    assert [k for k, _ in phone.got] == ["fall"]


def test_retries_slow_down_and_then_give_up(store, tmp_path):
    phone, clock = Phone(), Clock()
    phone.fail = DeliveryError("no network", retry=True)
    m = manager(store, tmp_path, phone, clock)
    m.test()
    waits = []
    while (again := m.deliver()) is not None:
        waits.append(again - clock.t)
        assert m.deliver() == again  # not due yet: nothing is sent
        clock.t = again
    assert waits == [2, 4, 8, 16, 32, 64, 128]
    (a,) = store.alerts()
    assert (a.delivery, a.attempts, a.error) == ("failed", MAX_ATTEMPTS, "no network")


def test_a_refusal_is_not_retried(store, tmp_path):
    phone = Phone()
    phone.fail = DeliveryError("the server answered 401", retry=False)
    m = manager(store, tmp_path, phone)
    m.test()
    assert m.deliver() is None and store.alerts()[0].delivery == "failed"


def test_an_old_alert_is_not_sent_late(store, tmp_path):
    phone, clock = Phone(), Clock()
    m = manager(store, tmp_path, phone, clock)
    m.test()
    clock.t += 7200
    assert m.deliver() is None and phone.got == [] and store.alerts()[0].error == "too old to send"


def test_picture_is_read_only_when_it_may_be_sent(store, tmp_path):
    fall(store)
    (tmp_path / "abc.jpg").write_bytes(b"jpeg")
    store.set_evidence("abc", "abc.jpg", None)
    phone = Phone(wants_picture=True)
    m = manager(store, tmp_path, phone)
    m.decide()
    m.test()
    m.deliver()
    assert phone.got == [("fall", b"jpeg"), ("test", None)]


def test_threads_deliver_and_close_promptly(store, tmp_path):
    phone = Phone()
    m = manager(store, tmp_path, phone)
    m.start()
    m.test()
    end = time.monotonic() + 5
    while not phone.got and time.monotonic() < end:
        time.sleep(0.01)
    m.close()
    assert phone.got == [("test", None)]
