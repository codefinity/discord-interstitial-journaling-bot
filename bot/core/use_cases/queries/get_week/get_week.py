"""The weekly review: a member's last seven days, and the patterns in them.

The timestamps are what make this possible: when they log most, how long they
usually go between switches, how often they drift. Patterns are shown as
observations, never as grades.
"""

from collections import Counter
from datetime import timedelta
from statistics import median

from bot.core.domain.entry import EntryKind
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driving.queries.journaling import EntryView
from bot.core.ports.driving.queries.review import DaySummary, GetWeekRequest, GetWeekUseCase, WeekView
from bot.core.use_cases.progress import member_timezone, progress_of, today_for

DAYS = 7


class GetWeek(GetWeekUseCase):
    def __init__(self, *, reader: JournalReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    async def execute(self, request: GetWeekRequest) -> WeekView:
        today = today_for(await member_timezone(self._reader, request.user_id), self._clock)
        first_day = today - timedelta(days=DAYS - 1)
        entries = await self._reader.entries_between(request.user_id, first_day, today)
        totals = await self._reader.totals(request.user_id, today=today)
        days = []
        for offset in range(DAYS):
            day = first_day + timedelta(days=offset)
            of_day = [entry for entry in entries if entry.local_day == day]
            moods = [int(entry.mood) for entry in of_day if entry.mood is not None]
            days.append(
                DaySummary(
                    day=day,
                    entries=len(of_day),
                    drifts=_count(of_day, EntryKind.DRIFT),
                    breaks=_count(of_day, EntryKind.BREAK),
                    average_mood=sum(moods) / len(moods) if moods else None,
                )
            )
        return WeekView(
            days=tuple(days),
            entries=len(entries),
            next_steps=sum(1 for entry in entries if entry.next_step is not None),
            drifts=_count(entries, EntryKind.DRIFT),
            breaks=_count(entries, EntryKind.BREAK),
            busiest_hour=_busiest_hour(entries),
            typical_gap_minutes=_typical_gap_minutes(entries),
            progress=progress_of(totals, today),
            tasks_done=_count(entries, EntryKind.END),
        )


def _count(entries: list[EntryView], kind: EntryKind) -> int:
    return sum(1 for entry in entries if entry.kind is kind)


def _busiest_hour(entries: list[EntryView]) -> int | None:
    """The hour on the member's clock with the most entries; the earliest of equals."""
    hours = Counter(entry.local_logged_at.hour for entry in entries)
    if not hours:
        return None
    return max(hours, key=lambda hour: (hours[hour], -hour))


def _typical_gap_minutes(entries: list[EntryView]) -> int | None:
    """The median time between two consecutive entries of the same day. Nights don't count as gaps."""
    gaps = [
        (after.logged_at - before.logged_at).total_seconds() / 60
        for before, after in zip(entries, entries[1:])
        if before.local_day == after.local_day
    ]
    return round(median(gaps)) if gaps else None
