"""Logging: short warnings on the terminal, and a small rotating file for finding out what went wrong.

The file has one JSON object per line. Passwords and tokens inside addresses are removed from every
record, including tracebacks. What the vision model says about a home is never logged.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

MAX_BYTES, BACKUPS = 1_000_000, 3
# A password may contain anything, also "@", "/" and quotes, so all before the last "@" of a word goes.
_ADDRESS = re.compile(r"\b([a-z][a-z0-9+.-]*://)(?:\S*@)?([^\s?'\"]*)(\?[^\s'\"]*)?", re.IGNORECASE)


def scrub(text: str) -> str:
    """Remove user names, passwords and query strings from every address in a text."""
    return _ADDRESS.sub(lambda m: m[1] + m[2] + ("?..." if m[3] else ""), text)


class JsonLines(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": dt.datetime.fromtimestamp(record.created).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": scrub(record.getMessage()),
        }
        if record.exc_info:
            line["error"] = scrub(self.formatException(record.exc_info))
        return json.dumps(line, ensure_ascii=False)


class Terminal(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return scrub(super().format(record))


def _not_a_closed_connection(record: logging.LogRecord) -> bool:
    """On Windows asyncio reports an error whenever a browser closes a connection first."""
    return not (record.exc_info and isinstance(record.exc_info[1], ConnectionError))


def setup_logging(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    file = RotatingFileHandler(
        directory / "oculyx.log", maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8"
    )
    file.setFormatter(JsonLines())
    file.setLevel(logging.INFO)
    terminal = logging.StreamHandler()
    terminal.setFormatter(Terminal("%(levelname)s: %(message)s"))
    terminal.setLevel(logging.WARNING)
    logging.basicConfig(level=logging.WARNING, handlers=[file, terminal], force=True)
    logging.getLogger("oculyx").setLevel(logging.INFO)
    logging.getLogger("asyncio").addFilter(_not_a_closed_connection)
