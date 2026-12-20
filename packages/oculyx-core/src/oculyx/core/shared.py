"""Something slow to load, made on first use and kept until closed."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Generic, Protocol, TypeVar


class Closable(Protocol):
    def close(self) -> None: ...


T = TypeVar("T", bound=Closable)


class Shared(Generic[T]):
    """`get` waits while another thread is loading. After a failure the next `get` tries again."""

    def __init__(self, make: Callable[[], T]) -> None:
        self._make = make
        self._value: T | None = None
        self._lock = threading.Lock()
        self.state = "not loaded"

    def get(self) -> T:
        with self._lock:
            if self._value is None:
                self.state = "loading"
                try:
                    self._value = self._make()
                except BaseException:
                    self.state = "failed"
                    raise
                self.state = "ready"
            return self._value

    def close(self) -> None:
        with self._lock:
            value, self._value, self.state = self._value, None, "not loaded"
        if value is not None:
            value.close()
