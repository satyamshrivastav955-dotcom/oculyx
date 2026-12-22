"""Does Oculyx try to reach another computer? Runs `oculyx run` on a video with every network call of the
program watched, and lists each attempt. It must be none.

    python experiments/offline.py [video]    # about a minute, most of it for loading the models
"""

from __future__ import annotations

import os
import socket
import sys
import tempfile
import traceback
from pathlib import Path

VIDEO = "data/suites/gmdcsa24/media/Subject 1/Fall/05.mp4"
THIS_COMPUTER = ("127.0.0.1", "::1", "localhost", "", None)


def main() -> int:
    attempts: list[tuple[str, object, list[str]]] = []
    connect, lookup = socket.socket.connect, socket.getaddrinfo

    def note(kind: str, host: object) -> None:
        if host not in THIS_COMPUTER:
            frames = traceback.extract_stack()[-8:-2]
            attempts.append((kind, host, [f"{Path(f.filename).name}:{f.lineno}" for f in frames]))

    def watched_connect(self, address):
        note("connect", address[0] if isinstance(address, tuple) else address)
        return connect(self, address)

    def watched_lookup(host, *args, **kwargs):
        note("look up", host)
        return lookup(host, *args, **kwargs)

    socket.socket.connect, socket.getaddrinfo = watched_connect, watched_lookup
    from oculyx.app.cli import main as oculyx

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        os.environ |= {"OCULYX_STORAGE_DATA_DIR": folder, "OCULYX_STORAGE_MODELS_DIR": "data/models"}
        code = oculyx(["run", "--source", sys.argv[1] if len(sys.argv) > 1 else VIDEO])
    print(f"\nattempts to reach another computer: {len(attempts)}")
    for attempt in attempts:
        print(*attempt)
    return code or bool(attempts)


if __name__ == "__main__":
    sys.exit(main())
