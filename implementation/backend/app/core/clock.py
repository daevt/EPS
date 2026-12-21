"""Injectable clock so tests can freeze or advance time deterministically."""

from collections.abc import Callable
from datetime import UTC, datetime


def _system_now() -> datetime:
    return datetime.now(UTC)


_now_fn: Callable[[], datetime] = _system_now


def now() -> datetime:
    """Current time, timezone-aware UTC."""
    return _now_fn()


def set_now(fn: Callable[[], datetime] | None) -> None:
    """Override the clock (tests only). ``None`` restores the system clock."""
    global _now_fn
    _now_fn = fn or _system_now
