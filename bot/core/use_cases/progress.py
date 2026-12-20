"""Helpers shared by the queries: a member's "today", and where they stand (XP, level, streak).

Only queries use this module: it reads the read side's records.
"""

from datetime import date

from bot.core.domain.rewards import level_for
from bot.core.domain.streaks import streak_of
from bot.core.domain.timezones import local_time
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.journal_reader import JournalReader, JournalTotals
from bot.core.ports.driving.queries.journaling import Progress


async def member_timezone(reader: JournalReader, user_id: int) -> str | None:
    profile = await reader.profile(user_id)
    return profile.timezone if profile is not None else None


def today_for(timezone: str | None, clock: Clock) -> date:
    """Today in the member's calendar."""
    return local_time(clock.now(), timezone).date()


def progress_of(totals: JournalTotals, today: date) -> Progress:
    return Progress(
        total_xp=totals.xp,
        level=level_for(totals.xp),
        streak=streak_of(totals.active_days, today),
        entries_today=totals.entries_today,
    )
