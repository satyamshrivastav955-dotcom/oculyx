import sqlite3
import subprocess
import sys

import pytest

from oculyx.memory.lock import AlreadyMonitoring, monitor_lock
from oculyx.memory.migrate import upgrade, version
from oculyx.memory.store import SCHEMA_VERSION, Delivery, EventStore, SchemaError, Verification

NOW = 1_800_000_000.0
# The schema as it was first released. Kept verbatim: upgrades must work on real old files.
V1 = """
CREATE TABLE sessions (
  id INTEGER PRIMARY KEY, live INTEGER NOT NULL, source TEXT NOT NULL,
  started REAL NOT NULL, watched_s REAL NOT NULL DEFAULT 0, status TEXT NOT NULL
);
CREATE TABLE incidents (
  id TEXT PRIMARY KEY,
  session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, person INTEGER NOT NULL,
  ts_start REAL NOT NULL, ts_detect REAL NOT NULL, wall REAL NOT NULL,
  verification TEXT NOT NULL, outcome TEXT NOT NULL, outcome_ts REAL, last_seen_ts REAL NOT NULL,
  rule_score REAL NOT NULL, description TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '', keyframe TEXT, clip TEXT{review}
);
CREATE INDEX incidents_wall ON incidents(wall);
CREATE TABLE observations (
  id INTEGER PRIMARY KEY,
  session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  ts REAL NOT NULL, kind TEXT NOT NULL, person INTEGER NOT NULL, text TEXT NOT NULL, incident_id TEXT
);
CREATE INDEX observations_time ON observations(session_id, ts);
CREATE VIRTUAL TABLE incident_text USING fts5(incident_id UNINDEXED, body, tokenize='porter unicode61');
INSERT INTO sessions VALUES (1, 1, 'camera 0', 1800000000.0, 90, 'stopped');
INSERT INTO incidents(id, session_id, kind, person, ts_start, ts_detect, wall, verification, outcome,
  last_seen_ts, rule_score, description) VALUES ('abc', 1, 'fall', 1, 10, 12, 1800000010.0, 'confirmed',
  'down', 60, 0.8, 'A man falls near a chair.');
INSERT INTO incident_text VALUES ('abc', 'A man falls near a chair.');
PRAGMA user_version=1;
"""


def old_store(path, review):
    db = sqlite3.connect(path)
    db.executescript(V1.replace("{review}", ", review TEXT NOT NULL DEFAULT ''" if review else ""))
    db.close()


def shape(path):
    """Tables with their columns and indexes, however the statements were written."""
    db = sqlite3.connect(path)
    try:
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {
            n: (sorted(r[1:] for r in db.execute(f"PRAGMA table_info({n})")), sorted(_indexes(db, n)))
            for n in names
        }
    finally:
        db.close()


def _indexes(db, table):
    return [r[1] for r in db.execute(f"PRAGMA index_list({table})")]


@pytest.fixture
def store(tmp_path):
    s = EventStore(tmp_path / "e.db")
    sid = s.start_session("camera 0", True, NOW)
    s.add_incident(sid, "abc", kind="fall", person=1, ts_start=10, ts_detect=12, rule_score=0.8)
    yield s
    s.close()


@pytest.mark.parametrize("review", [False, True])
def test_an_old_store_is_refused_then_upgraded_with_a_backup(tmp_path, review):
    old_store(tmp_path / "old.db", review)
    with pytest.raises(SchemaError, match="oculyx db upgrade"):
        EventStore(tmp_path / "old.db")
    backup = upgrade(tmp_path / "old.db")
    assert version(backup) == 1 and version(tmp_path / "old.db") == SCHEMA_VERSION
    EventStore(tmp_path / "fresh.db").close()
    assert {k: sorted(c[0] for c in v[0]) for k, v in shape(tmp_path / "old.db").items()} == {
        k: sorted(c[0] for c in v[0]) for k, v in shape(tmp_path / "fresh.db").items()
    }
    s = EventStore(tmp_path / "old.db")
    (row,) = s.search("chairs")
    assert (row.id, row.review, row.probability) == ("abc", "", None)
    s.add_alert("fall", 3, "t", "b", NOW, Delivery.LOCAL, "abc")
    s.close()
    assert upgrade(tmp_path / "old.db") is None


def test_a_failed_upgrade_changes_nothing(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    old_store(path, False)
    before = shape(path)

    def broken(db):
        db.execute("ALTER TABLE incidents ADD COLUMN review TEXT")
        raise RuntimeError("power cut")

    monkeypatch.setattr("oculyx.memory.migrate.STEPS", {1: broken})
    with pytest.raises(RuntimeError, match="power cut"):
        upgrade(path)
    assert shape(path) == before and version(path) == 1
    with pytest.raises(RuntimeError, match="already exists"):  # the first backup is never overwritten
        upgrade(path)


def test_a_newer_store_is_refused(tmp_path):
    db = sqlite3.connect(tmp_path / "new.db")
    db.execute(f"PRAGMA user_version={SCHEMA_VERSION + 1}")
    db.close()
    with pytest.raises(SchemaError, match="newer Oculyx"):
        EventStore(tmp_path / "new.db")


def test_verdict_and_description_arrive_separately(store):
    store.set_verdict("abc", Verification.CONFIRMED, model="m", probability=0.94)
    assert store.incident("abc").description == "" and store.incident("abc").probability == 0.94
    store.set_description("abc", "A woman slips on a rug.")
    assert store.incident("abc").verification == "confirmed" and store.search("rugs")[0].id == "abc"


def test_acknowledging_one_alert_covers_its_incident_only(store):
    first = store.add_alert("fall", 3, "Fall", "now", NOW, Delivery.QUEUED, "abc")
    store.add_alert("still_down", 3, "Still down", "1 min", NOW + 60, Delivery.LOCAL, "abc")
    other = store.add_alert("camera_lost", 2, "Camera lost", "", NOW + 61, Delivery.LOCAL)
    assert [a.id for a in store.alerts(delivery=Delivery.QUEUED)] == [first]
    store.set_delivery(first, Delivery.FAILED, 5, "timeout")
    assert store.acknowledge(first, NOW + 70) and not store.acknowledge(999, NOW)
    assert [(a.kind, a.acknowledged) for a in store.alerts()] == [
        ("camera_lost", None),
        ("still_down", NOW + 70),
        ("fall", NOW + 70),
    ]
    assert store.acknowledge(other, NOW + 80) and store.alerts()[0].acknowledged == NOW + 80
    assert (store.alerts(incident_id="abc")[1].delivery, store.alerts()[2].error) == ("failed", "timeout")


def test_deleting_an_incident_leaves_no_trace(store, tmp_path):
    sid = store.sessions()[0].id
    (tmp_path / "abc.jpg").write_bytes(b"x")
    store.set_evidence("abc", "abc.jpg", None)
    store.set_description("abc", "A man falls.")
    store.add_observation(sid, 10, "fall", 1, "Person 1 appeared to fall", "abc")
    store.add_observation(sid, 5, "entered", 1, "Person 1 came into view", None)
    store.add_alert("fall", 3, "Fall", "now", NOW, Delivery.LOCAL, "abc")
    assert store.delete_incident("abc", tmp_path) and not store.delete_incident("abc", tmp_path)
    assert not (tmp_path / "abc.jpg").exists()
    assert (store.incidents(), store.search("falls"), store.alerts()) == ([], [], [])
    assert [o.kind for o in store.observations(sid, 0, 99)] == ["entered"]


def test_only_one_monitor_per_store_even_after_a_crash(tmp_path):
    hold = (
        "import sys,pathlib\nfrom oculyx.memory.lock import monitor_lock\n"
        "with monitor_lock(pathlib.Path(sys.argv[1])):\n print('held', flush=True); sys.stdin.read()"
    )
    other = subprocess.Popen(
        [sys.executable, "-c", hold, str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    assert other.stdout.readline().strip() == "held"
    with pytest.raises(AlreadyMonitoring), monitor_lock(tmp_path, wait_s=0.2):
        pass
    other.kill()
    other.wait()
    with monitor_lock(tmp_path):
        pass
