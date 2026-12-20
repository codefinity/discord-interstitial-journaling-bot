"""Write side: port for storing journal entries.

The commands use it. Queries read through JournalReader instead (see
docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

from bot.core.domain.entry import Entry, NewEntry


@dataclass(frozen=True)
class EntryCounts:
    """What LogEntry needs to know about a member's journal to decide which badges an entry unlocks."""

    entries: int
    next_steps: int
    """Entries with a next step."""
    drifts: int
    wraps: int
    reflections: int
    entries_on_day: int
    """Entries on the day asked about, in the member's calendar."""
    active_days: tuple[date, ...]
    """Every day the member logged something on, oldest first."""


class EntryRepository(ABC):
    @abstractmethod
    async def add(self, entry: NewEntry) -> int:
        """Save a new entry and return its ID. IDs grow with time, so they order a member's entries."""

    @abstractmethod
    async def get(self, entry_id: int) -> Entry | None:
        """Return the entry, or None if there is none with this ID."""

    @abstractmethod
    async def latest(self, user_id: int) -> Entry | None:
        """Return the member's most recent entry, or None if they have none."""

    @abstractmethod
    async def delete(self, entry_id: int) -> bool:
        """Delete the entry. Return False if it was already gone.

        Badges it unlocked stay unlocked.
        """

    @abstractmethod
    async def counts(self, user_id: int, *, day: date) -> EntryCounts:
        """Return the counts of the member's entries, with those of the given day."""
