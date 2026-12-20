"""The system clock (driven adapter for the Clock port)."""

from datetime import UTC, datetime

from bot.core.ports.driven.clock import Clock


class SystemClock(Clock):
    def now(self) -> datetime:
        return datetime.now(UTC)
