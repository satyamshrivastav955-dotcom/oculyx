from oculyx.core.types import Detection, EventCandidate, EventKind, Track
from oculyx.events.monitor import Kind, Outcome, SceneMonitor

STAND, LIE, SIT = (60, 180), (170, 60), (70, 90)


def person(shape, track=1, x=300):
    w, h = shape
    return Track(track, Detection("person", 0.9, (x - w / 2, 300 - h, x + w / 2, 300)), 10, 0)


def candidate(ts, track=1):
    return EventCandidate("cam", EventKind.FALL, ts - 1, ts, 0.8, {"upright_height_px": 180}, (track,))


class Run:
    def __init__(self):
        self.dismissed = set()
        self.m = SceneMonitor(dismissed=self.dismissed.__contains__)
        self.t, self.obs, self.opened = 0.0, [], []

    def step(self, seconds, *tracks, fall=None):
        for i in range(round(seconds * 10)):
            u = self.m.update(self.t, tracks, [candidate(self.t, fall)] if fall and i == 0 else [])
            self.obs += u.observations
            self.opened += u.opened
            self.t = round(self.t + 0.1, 3)
        return self

    def kinds(self):
        return [o.kind for o in self.obs]


def test_fall_then_standing_up_is_a_recovery_with_the_right_time():
    r = Run().step(2, person(STAND)).step(5, person(LIE), fall=1).step(2, person(STAND))
    (inc,) = r.opened
    assert inc.outcome is Outcome.RECOVERED and abs(inc.outcome_ts - 7.0) < 0.01
    assert r.kinds() == [Kind.ENTERED, Kind.FALL, Kind.RECOVERED]


def test_staying_down_is_not_a_recovery():
    r = Run().step(2, person(STAND)).step(30, person(LIE), fall=1)
    assert r.opened[0].outcome is Outcome.DOWN and r.m.open_incidents() == r.opened
    assert r.opened[0].last_seen_ts > 31


def test_sitting_up_on_the_floor_or_a_brief_flicker_is_not_a_recovery():
    r = Run().step(2, person(STAND)).step(2, person(LIE), fall=1).step(5, person(SIT))
    r.step(1, person(LIE)).step(0.5, person(STAND)).step(1, person(LIE))
    assert r.opened[0].outcome is Outcome.DOWN


def test_repeated_triggers_while_down_are_one_incident():
    r = Run().step(2, person(STAND)).step(3, person(LIE), fall=1).step(3, person(LIE), fall=1)
    assert len(r.opened) == 1


def test_a_false_alarm_does_not_hide_a_later_fall():
    """Someone lies down on a bed, which is judged harmless, and falls out of it later."""
    r = Run().step(2, person(STAND)).step(9, person(LIE), fall=1)
    r.dismissed.add(r.opened[0].incident_id)
    r.step(9, person(LIE), fall=1).step(9, person(LIE), fall=1)
    bed, floor = r.opened  # the third trigger belongs to the fall
    assert r.m.open_incidents() == [bed, floor] and r.m.tracks_down() == {1}
    r.step(7).step(1, person(LIE)).step(2, person(STAND))
    assert bed.outcome is floor.outcome is Outcome.RECOVERED and bed.outcome_ts == floor.outcome_ts
    assert r.kinds()[-3:] == [Kind.LOST, Kind.SEEN_AGAIN, Kind.RECOVERED]  # each is said once
    assert {o.incident_id for o in r.obs[-3:]} == {floor.incident_id} and r.m.open_incidents() == []


def test_a_trigger_much_later_is_another_fall_even_if_nobody_judged_the_first():
    r = Run().step(2, person(STAND)).step(299, person(LIE), fall=1).step(3, person(LIE), fall=1)
    assert len(r.opened) == 1
    r.step(3, person(LIE), fall=1)
    assert len(r.opened) == 2 and r.opened[0].last_seen_ts == r.opened[1].last_seen_ts


def test_sitting_up_after_a_second_fall_is_still_compared_with_standing():
    low = EventCandidate("cam", EventKind.FALL, 9, 10, 0.8, {"upright_height_px": 60}, (1,))
    r = Run().step(2, person(STAND)).step(8, person(LIE), fall=1)
    r.dismissed.add(r.opened[0].incident_id)
    r.opened += r.m.update(r.t, [person(LIE)], [low]).opened
    r.step(5, person(SIT))
    assert [i.outcome for i in r.opened] == [Outcome.DOWN, Outcome.DOWN]


def test_a_second_fall_after_recovery_is_a_new_incident():
    r = Run().step(1, person(LIE), fall=1).step(2, person(STAND)).step(1, person(LIE), fall=1)
    assert len(r.opened) == 2


def test_broken_track_continues_the_same_person_and_incident():
    r = Run().step(2, person(STAND)).step(1, person(LIE), fall=1).step(20).step(2, person(STAND, track=9))
    assert r.opened[0].outcome is Outcome.RECOVERED
    assert r.kinds() == [Kind.ENTERED, Kind.FALL, Kind.LOST, Kind.SEEN_AGAIN, Kind.RECOVERED]


def test_vanishing_while_down_is_lost_not_recovered():
    r = Run().step(2, person(STAND)).step(1, person(LIE), fall=1).step(70)
    assert r.opened[0].outcome is Outcome.LOST and r.kinds().count(Kind.LOST) == 1


def test_someone_else_far_away_does_not_recover_the_incident():
    r = Run().step(2, person(STAND)).step(1, person(LIE), fall=1).step(6, person(STAND, track=2, x=900))
    assert r.opened[0].outcome is Outcome.LOST
    assert r.kinds().count(Kind.ENTERED) == 2


def test_enter_and_leave():
    assert Run().step(2, person(STAND)).step(6).kinds() == [Kind.ENTERED, Kind.LEFT]


def test_a_fall_reported_after_the_person_vanished_is_recorded_as_lost_when_last_seen():
    r = Run().step(2, person(STAND)).step(1).step(8, fall=1)
    (inc,) = r.opened
    assert inc.outcome is Outcome.LOST and abs(inc.last_seen_ts - 1.9) < 0.01


def lengthwise(top):
    """Someone who fell towards the camera: as tall and narrow as when standing, only further down."""
    return Track(1, Detection("person", 0.9, (270, top, 330, top + 180)), 10, 0)


def fell_lengthwise(ts):
    return EventCandidate(
        "cam", EventKind.FALL, ts - 1, ts, 0.8, {"upright_height_px": 180, "head_y": 290}, (1,)
    )


def test_lying_lengthwise_is_not_mistaken_for_standing():
    m = SceneMonitor()
    for i in range(20):
        m.update(i / 10, [lengthwise(120)], [])
    (inc,) = m.update(2.0, [lengthwise(290)], [fell_lengthwise(2.0)]).opened
    for i in range(21, 80):
        m.update(i / 10, [lengthwise(290 + i % 3)], [])
    assert inc.outcome is Outcome.DOWN
    for i in range(80, 100):  # they stand up, nearer to the camera than before
        m.update(i / 10, [lengthwise(200)], [])
    assert inc.outcome is Outcome.RECOVERED and abs(inc.outcome_ts - 8.0) < 0.01


def test_standing_before_a_fall_out_of_sight_does_not_count_as_getting_up():
    r = Run().step(2, person(STAND)).step(1).step(1, fall=1).step(0.5, person(STAND))
    assert r.opened[0].outcome is Outcome.DOWN  # seen again for half a second: too short to say
    r.step(1, person(STAND))
    assert r.opened[0].outcome is Outcome.RECOVERED and abs(r.opened[0].outcome_ts - 4.0) < 0.01


def test_a_second_rule_is_not_silenced_by_the_dismissal_of_the_first():
    """Both rules report the same fall while the first report is still being checked."""
    r = Run().step(2, person(STAND)).step(1, person(LIE), fall=1).step(1, person(LIE), fall=1)
    assert len(r.opened) == 1  # so far it is one fall
    r.dismissed.add(r.opened[0].incident_id)
    r.step(3, person(LIE))
    first, second = r.opened
    assert first.candidate.ts_detect == 2.0 and second.candidate.ts_detect == 3.0
    r.dismissed.add(second.incident_id)
    assert len(r.step(9, person(LIE)).opened) == 2


def test_a_second_report_is_forgotten_when_its_pictures_are_gone():
    r = Run().step(2, person(STAND)).step(1, person(LIE), fall=1).step(6, person(LIE), fall=1)
    r.dismissed.add(r.opened[0].incident_id)
    assert len(r.step(5, person(LIE)).opened) == 1


def test_a_confirmed_fall_raises_no_second_alarm():
    r = Run().step(2, person(STAND)).step(1, person(LIE), fall=1).step(9, person(LIE), fall=1)
    assert len(r.opened) == 1
