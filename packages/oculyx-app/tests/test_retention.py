import threading

from oculyx.app.retention import retention


class Store:
    """Counts the clean-ups, and fails at the first."""

    def __init__(self):
        self.tries, self.twice = 0, threading.Event()

    def purge(self, before, evidence):
        self.tries += 1
        if self.tries == 1:
            raise OSError("the disk was busy")
        self.twice.set()
        return 1


def test_old_incidents_are_deleted_again_and_again_while_running(tmp_path):
    store = Store()
    with retention(store, tmp_path, days=30, every_s=0.01):
        assert store.twice.wait(5), "a failure ended the clean-up, or it ran only once"
    tries = store.tries
    assert not any(t.name == "oculyx-retention" for t in threading.enumerate()) and store.tries == tries
