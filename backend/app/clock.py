"""Injectable clock so synthetic sessions can simulate realistic durations deterministically."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_now: ContextVar[Callable[[], float]] = ContextVar("pf_now", default=time.time)


def now() -> float:
    return _now.get()()


class FakeClock:
    """Manually advanced clock for scripted sessions."""

    def __init__(self, start: float) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


@contextmanager
def use_clock(clock: Callable[[], float]) -> Iterator[None]:
    token = _now.set(clock)
    try:
        yield
    finally:
        _now.reset(token)
