"""Port for the current time.

The core decides which day an entry belongs to, whether a nudge is due, and
how long ago something happened, so it needs "now". Asking a port instead of
the system clock lets the tests choose the time. Unlike the other ports it is
not async: reading the clock never waits.
"""

from abc import ABC, abstractmethod
from datetime import datetime


class Clock(ABC):
    @abstractmethod
    def now(self) -> datetime:
        """The current time, as an aware datetime in UTC."""
