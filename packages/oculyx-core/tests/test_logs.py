import json
import logging

import pytest

from oculyx.core.logs import scrub, setup_logging


@pytest.mark.parametrize(
    ("text", "clean"),
    [
        ("lost rtsp://admin:p%40ss@10.0.0.5/live now", "lost rtsp://10.0.0.5/live now"),
        ("lost 'rtsp://admin:p@/s?'s@10.0.0.5/live' now", "lost 'rtsp://10.0.0.5/live' now"),
        ("GET https://cam.lan/x?token=abc failed", "GET https://cam.lan/x?... failed"),
        ("rtsp://a:b@one/x and rtsp://c:d@two/y", "rtsp://one/x and rtsp://two/y"),
        ("user@example.com is not an address with a scheme", None),
        ("camera 0 did not respond", None),
    ],
)
def test_scrub(text, clean):
    assert scrub(text) == (clean or text)


def test_file_has_one_json_object_per_line_and_no_passwords(tmp_path, capsys):
    old = logging.getLogger().handlers[:]
    setup_logging(tmp_path)
    log = logging.getLogger("oculyx.test")
    try:
        log.info("watching %s", "rtsp://admin:secret@cam/live")
        try:
            raise OSError("cannot open rtsp://admin:secret@cam/live")
        except OSError:
            log.exception("failed")
        try:
            raise ConnectionResetError("closed by the browser")
        except ConnectionResetError:
            logging.getLogger("asyncio").exception("Exception in callback")
        for h in logging.getLogger().handlers:
            h.flush()
        text = (tmp_path / "oculyx.log").read_text(encoding="utf-8")
        lines = [json.loads(line) for line in text.splitlines()]
        assert [x["level"] for x in lines] == ["info", "error"] and "OSError" in lines[1]["error"]
        shown = capsys.readouterr().err
        assert "secret" not in text + shown and "failed" in shown and "watching" not in shown
    finally:
        for h in logging.getLogger().handlers:
            h.close()
        logging.basicConfig(handlers=old, force=True)
