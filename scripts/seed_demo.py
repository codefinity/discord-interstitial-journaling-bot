"""Fills a member's journal in a dev database with a week of demo entries, to see /today, /week and /progress with data.

An operator tool, and its own composition root, like main.py. It logs the
entries through the same LogEntry use case as the bot, with a clock that it
moves through the past week, so XP, bonuses, streaks and badges come out
exactly as if the member had logged them. It needs no connection to Discord:
it trusts the channel it is given.

    uv run python -m scripts.seed_demo --profile dev --user <your Discord user ID>

It refuses to run without --profile, so demo entries never land in the real
database, and refuses a member whose journal already has entries, because
entries must be logged in the order of their times.
"""

import argparse
import asyncio
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from bot.adapters.driven.sqlalchemy.achievement_repository import SqlAlchemyAchievementRepository
from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.entry_repository import SqlAlchemyEntryRepository
from bot.adapters.driven.sqlalchemy.profile_repository import SqlAlchemyProfileRepository
from bot.core.domain.entry import EntryKind, Mood
from bot.core.domain.timezones import local_time, resolve_timezone, zone_of
from bot.core.ports.driven.chat_platform import ChannelInfo, ChatPlatform
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driving.commands.journaling import LogEntryRequest
from bot.core.ports.driving.commands.settings import SetTimezoneRequest
from bot.core.use_cases.commands.log_entry import LogEntry
from bot.core.use_cases.commands.set_timezone import SetTimezone
from main import load_settings

NOTE, BREAK, DRIFT, WRAP = EntryKind.NOTE, EntryKind.BREAK, EntryKind.DRIFT, EntryKind.WRAP

# (days ago, [(local time, kind, text, next step, mood)]). Three days ago is a
# rest day: the streak survives it.
DEMO_WEEK: list[tuple[int, list[tuple[str, EntryKind, str | None, str | None, Mood | None]]]] = [
    (6, [
        ("09:05", NOTE, "Starting the day. Coffee, inbox at zero-ish.", "open the quarterly report", Mood.OKAY),
        ("09:50", NOTE, "Report outline done. Felt slow to start, then fine.", "write the summary paragraph", Mood.GOOD),
        ("10:40", DRIFT, None, None, None),
        ("10:55", NOTE, "Back from a news rabbit hole. Summary half done.", "finish the summary", Mood.LOW),
        ("12:10", BREAK, "Lunch", None, None),
        ("13:05", NOTE, "Summary finished! Sent to Priya for review.", "reply to the three Slack threads", Mood.GOOD),
        ("17:30", WRAP, "Report drafted, reviewed by lunch. Afternoon meetings ate the rest.", "read Priya's comments", Mood.GOOD),
    ]),
    (5, [
        ("08:45", NOTE, "Early start. Read Priya's comments: mostly small.", "fix the chart labels", Mood.GOOD),
        ("09:30", NOTE, "Charts fixed.", "book the dentist (5 min, do it now)", Mood.GREAT),
        ("09:40", NOTE, "Dentist booked. Tiny win.", "draft the hiring email", Mood.GREAT),
        ("11:00", DRIFT, None, None, None),
        ("11:20", NOTE, "Drifted into tab cleanup. Fine. Email drafted.", "send it after lunch", Mood.OKAY),
        ("12:30", BREAK, None, None, None),
    ]),
    (4, [
        ("10:15", NOTE, "Late start, slept badly. Gentle day.", "one small task: file the receipts", Mood.LOW),
        ("10:45", NOTE, "Receipts filed.", "review the design doc", Mood.OKAY),
        ("14:00", NOTE, "Design doc reviewed, left 6 comments.", "walk", Mood.OKAY),
        ("14:05", BREAK, "Walk", None, None),
    ]),
    (2, [
        ("09:20", NOTE, "Back after a day off. Picking up the hiring email.", "send the hiring email", Mood.OKAY),
        ("09:35", NOTE, "Sent!", "plan the sprint board", Mood.GOOD),
        ("11:10", NOTE, "Sprint board planned with the team.", "lunch", Mood.GOOD),
        ("11:15", BREAK, None, None, None),
        ("16:00", DRIFT, None, None, None),
        ("16:10", NOTE, "Afternoon slump. Did the easy admin instead.", "stop for today", Mood.DRAINED),
        ("16:15", WRAP, "Good morning, slow afternoon. That's okay.", "start with the API ticket", Mood.OKAY),
    ]),
    (1, [
        ("09:00", NOTE, "API ticket: read the code path.", "write the failing test", Mood.GOOD),
        ("09:45", NOTE, "Failing test written.", "make it pass", Mood.GREAT),
        ("10:30", NOTE, "Passing! Opened the PR.", "answer review comments when they come", Mood.GREAT),
        ("12:00", BREAK, None, None, None),
        ("13:00", NOTE, "Review comments answered.", "prepare tomorrow's demo", Mood.GOOD),
    ]),
    (0, [
        ("09:10", NOTE, "Demo prep: wrote the outline.", "record a dry run", Mood.GOOD),
        ("10:00", DRIFT, None, None, None),
        ("10:05", NOTE, "Caught myself scrolling after 5 min. Dry run recorded.", "send the recording to the team", Mood.OKAY),
    ]),
]


class ScriptClock(Clock):
    def __init__(self, now: datetime) -> None:
        self.current = now

    def now(self) -> datetime:
        return self.current


class TrustedChannel(ChatPlatform):
    """The one channel the operator named, which the member can see. Nothing else exists."""

    def __init__(self, channel_id: int, guild_id: int) -> None:
        self._channel = ChannelInfo(channel_id=channel_id, guild_id=guild_id, name="journal")

    async def get_text_channel(self, channel_id: int) -> ChannelInfo | None:
        return self._channel if channel_id == self._channel.channel_id else None

    async def can_view_channel(self, *, guild_id: int, channel_id: int, user_id: int) -> bool:
        return channel_id == self._channel.channel_id


async def seed(
    database_path: Path | str,
    *,
    user_id: int,
    channel_id: int,
    guild_id: int = 0,
    timezone: str | None = None,
    now: datetime | None = None,
) -> int:
    """Log the demo week for the member, up to now, and return how many entries were added."""
    now = now or datetime.now(UTC)
    database = await Database.open(database_path)
    try:
        entries = SqlAlchemyEntryRepository(database.sessions)
        profiles = SqlAlchemyProfileRepository(database.sessions)
        if await entries.latest(user_id) is not None:
            raise SystemExit(f"Member {user_id} already has entries in {database_path}. Seed a member with none.")
        if timezone is not None:
            await SetTimezone(profiles=profiles).execute(SetTimezoneRequest(user_id=user_id, timezone=timezone))
            timezone = resolve_timezone(timezone)
        clock = ScriptClock(now)
        log_entry = LogEntry(
            platform=TrustedChannel(channel_id, guild_id),
            entries=entries,
            profiles=profiles,
            achievements=SqlAlchemyAchievementRepository(database.sessions),
            clock=clock,
            journal_channel_ids=frozenset({channel_id}),
        )
        today = local_time(now, timezone).date()
        added = 0
        for days_ago, day in DEMO_WEEK:
            for clock_time, kind, text, next_step, mood in day:
                moment = _moment(today - timedelta(days=days_ago), clock_time, timezone)
                if moment > now:
                    continue  # Today's entries only up to now.
                clock.current = moment
                await log_entry.execute(
                    LogEntryRequest(user_id, channel_id, kind, text=text, next_step=next_step, mood=mood)
                )
                added += 1
        return added
    finally:
        await database.close()


def _moment(day: date, clock_time: str, timezone: str | None) -> datetime:
    """The UTC time of a time on the member's clock."""
    return datetime.combine(day, time.fromisoformat(clock_time), tzinfo=zone_of(timezone)).astimezone(UTC)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.seed_demo",
        description="Fill a member's journal in a dev database with a week of demo entries.",
    )
    parser.add_argument("--profile", required=True, help="the profile whose database to fill, such as dev (never .env)")
    parser.add_argument("--user", type=int, required=True, help="the member's Discord user ID")
    parser.add_argument("--channel", type=int, help="the journal channel to log in (default: the first in JOURNAL_CHANNEL_IDS)")
    parser.add_argument("--guild-id", type=int, default=0, help="the channel's server ID, kept with each entry (optional)")
    parser.add_argument("--timezone", help="the member's timezone, such as Kolkata (default: their days follow UTC)")
    args = parser.parse_args(argv)

    settings = load_settings(args.profile)
    channel_id = args.channel if args.channel is not None else min(settings.journal_channel_ids)
    if channel_id not in settings.journal_channel_ids:
        raise SystemExit(f"Channel {channel_id} is not in JOURNAL_CHANNEL_IDS of .env.{args.profile}.")
    added = asyncio.run(
        seed(
            settings.database_path,
            user_id=args.user,
            channel_id=channel_id,
            guild_id=args.guild_id,
            timezone=args.timezone,
        )
    )
    print(f"Added {added} demo entries for member {args.user} to {settings.database_path}.")


if __name__ == "__main__":
    main()
