"""Starts the bot.

This is the composition root: the only place that reads the configuration and
decides which adapters the core uses.
"""

import argparse
import asyncio
import logging
import os
import re
from collections import ChainMap
from collections.abc import Mapping
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path

import discord
from dotenv import dotenv_values

from bot.adapters.driven.discord.chat_platform import DiscordChatPlatform
from bot.adapters.driven.sqlalchemy.achievement_repository import SqlAlchemyAchievementRepository
from bot.adapters.driven.sqlalchemy.database import Database, OutdatedDatabase
from bot.adapters.driven.sqlalchemy.entry_repository import SqlAlchemyEntryRepository
from bot.adapters.driven.sqlalchemy.pomodoro_repository import SqlAlchemyPomodoroRepository
from bot.adapters.driven.sqlalchemy.profile_repository import SqlAlchemyProfileRepository
from bot.adapters.driven.sqlalchemy.task_repository import SqlAlchemyTaskRepository
from bot.adapters.driven.sqlite.journal_reader import SqliteJournalReader
from bot.adapters.driven.system.clock import SystemClock
from bot.adapters.driving.discord.client import JournalClient
from bot.adapters.driving.discord.use_cases import DiscordUseCases
from bot.core.ports.driven.achievement_repository import AchievementRepository
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.entry_repository import EntryRepository
from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driven.pomodoro_repository import PomodoroRepository
from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.ports.driven.task_repository import TaskRepository
from bot.core.use_cases.commands.delete_entry import DeleteEntry
from bot.core.use_cases.commands.end_task import EndTask
from bot.core.use_cases.commands.erase_journal import EraseJournal
from bot.core.use_cases.commands.finish_timer import FinishTimer
from bot.core.use_cases.commands.log_entry import LogEntry
from bot.core.use_cases.commands.record_nudge_sent import RecordNudgeSent
from bot.core.use_cases.commands.set_nudges import SetNudges
from bot.core.use_cases.commands.set_pomodoro import SetPomodoro
from bot.core.use_cases.commands.set_timezone import SetTimezone
from bot.core.use_cases.commands.snooze_nudges import SnoozeNudges
from bot.core.use_cases.commands.start_focus import StartFocus
from bot.core.use_cases.commands.start_task import StartTask
from bot.core.use_cases.commands.stop_timer import StopTimer
from bot.core.use_cases.queries.export_journal import ExportJournal
from bot.core.use_cases.queries.get_day import GetDay
from bot.core.use_cases.queries.get_entry import GetEntry
from bot.core.use_cases.queries.get_entry_receipt import GetEntryReceipt
from bot.core.use_cases.queries.get_log_prompt import GetLogPrompt
from bot.core.use_cases.queries.get_progress import GetProgress
from bot.core.use_cases.queries.get_settings import GetSettings
from bot.core.use_cases.queries.get_timer import GetTimer
from bot.core.use_cases.queries.get_week import GetWeek
from bot.core.use_cases.queries.list_due_nudges import ListDueNudges
from bot.core.use_cases.queries.list_due_timers import ListDueTimers

log = logging.getLogger(__name__)

PROJECT_DIR = Path(__file__).resolve().parent
PROFILE_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")


@dataclass(frozen=True)
class Settings:
    token: str
    journal_channel_ids: frozenset[int]
    database_path: Path


def parse_channel_ids(raw: str) -> frozenset[int]:
    """Parse channel IDs separated by commas, or raise ValueError.

    Spaces and empty entries (such as a trailing comma) are ignored.
    """
    entries = [entry.strip() for entry in raw.split(",") if entry.strip()]
    if not entries or not all(entry.isdecimal() for entry in entries):
        raise ValueError(f"not a list of channel IDs: {raw!r}")
    return frozenset(int(entry) for entry in entries)


def env_file(profile: str | None, directory: Path = PROJECT_DIR) -> Path:
    """The file a profile's settings are in: .env, or .env.<profile> for a named profile such as dev."""
    return directory / (".env" if profile is None else f".env.{profile}")


def default_database_path(profile: str | None) -> Path:
    """journal.db, or journal-<profile>.db for a named profile, so that each profile has its own database."""
    return Path("journal.db" if profile is None else f"journal-{profile}.db")


def read_env(
    profile: str | None, *, environ: Mapping[str, str] = os.environ, directory: Path = PROJECT_DIR
) -> Mapping[str, str]:
    """A profile's settings: the values in its file, where environment variables win.

    A named profile reads only its own file, never .env, so it can't pick up the
    real bot's settings. Its file must exist; .env may be missing, because the
    settings can all come from environment variables.
    """
    path = env_file(profile, directory)
    if profile is not None:
        if not PROFILE_NAME.fullmatch(profile):
            raise SystemExit(f"{profile!r} is not a profile name. Use lowercase letters, digits, - and _, such as dev.")
        if not path.is_file():
            raise SystemExit(
                f"There is no {path.name} file for the {profile} profile. Copy .env.example to "
                f"{path.name} and fill it in (see docs/Develop.md)."
            )
    values = dotenv_values(path) if path.is_file() else {}
    return ChainMap(dict(environ), {key: value for key, value in values.items() if value is not None})


def check_separate(profile: str, *, database_path: Path, directory: Path = PROJECT_DIR) -> None:
    """Refuse a named profile that uses the database that .env uses.

    A profile may use the same bot (token) and channels as .env, but a shared
    database would mix test entries with members' real journals.
    """
    default_file = env_file(None, directory)
    if not default_file.is_file():
        return
    defaults = dotenv_values(default_file)
    name = env_file(profile, directory).name
    default_database = Path((defaults.get("DATABASE_PATH") or "").strip() or default_database_path(None))
    if database_path.resolve() == default_database.resolve():
        raise SystemExit(
            f"{name} uses the same database as .env ({default_database}). Remove DATABASE_PATH "
            f"from {name}, so that the {profile} profile uses {default_database_path(profile)}."
        )


def load_settings(
    profile: str | None = None, *, environ: Mapping[str, str] = os.environ, directory: Path = PROJECT_DIR
) -> Settings:
    """Read the settings of a profile: .env by default, or .env.<profile>, such as .env.dev."""
    values = read_env(profile, environ=environ, directory=directory)
    name = env_file(profile, directory).name

    token = values.get("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit(f"DISCORD_TOKEN is not set. Add the bot's token to the {name} file.")

    try:
        journal_channel_ids = parse_channel_ids(values.get("JOURNAL_CHANNEL_IDS", ""))
    except ValueError:
        raise SystemExit(
            "JOURNAL_CHANNEL_IDS must list the numeric IDs of the journal text channels, separated by commas."
        ) from None

    database_path = Path(values.get("DATABASE_PATH", "").strip() or default_database_path(profile))
    if profile is not None:
        check_separate(profile, database_path=database_path, directory=directory)

    return Settings(token=token, journal_channel_ids=journal_channel_ids, database_path=database_path)


def build_use_cases(
    *,
    platform: ChatPlatform,
    entries: EntryRepository,
    profiles: ProfileRepository,
    achievements: AchievementRepository,
    tasks: TaskRepository,
    pomodoros: PomodoroRepository,
    reader: JournalReader,
    clock: Clock,
    journal_channel_ids: frozenset[int],
) -> DiscordUseCases:
    """Wire the use cases to the driven adapters: commands to the write side, queries to the read side."""
    writers = dict(
        platform=platform,
        entries=entries,
        profiles=profiles,
        achievements=achievements,
        tasks=tasks,
        pomodoros=pomodoros,
        clock=clock,
        journal_channel_ids=journal_channel_ids,
    )
    return DiscordUseCases(
        log_entry=LogEntry(**writers),
        start_task=StartTask(**writers),
        end_task=EndTask(**writers),
        delete_entry=DeleteEntry(entries=entries, tasks=tasks),
        set_timezone=SetTimezone(profiles=profiles),
        set_nudges=SetNudges(
            platform=platform, profiles=profiles, clock=clock, journal_channel_ids=journal_channel_ids
        ),
        snooze_nudges=SnoozeNudges(profiles=profiles, clock=clock),
        record_nudge_sent=RecordNudgeSent(profiles=profiles, clock=clock),
        erase_journal=EraseJournal(profiles=profiles),
        set_pomodoro=SetPomodoro(pomodoros=pomodoros),
        start_focus=StartFocus(
            platform=platform, tasks=tasks, pomodoros=pomodoros, clock=clock, journal_channel_ids=journal_channel_ids
        ),
        stop_timer=StopTimer(pomodoros=pomodoros, clock=clock),
        finish_timer=FinishTimer(tasks=tasks, pomodoros=pomodoros, clock=clock),
        get_entry_receipt=GetEntryReceipt(reader=reader, clock=clock),
        get_entry=GetEntry(reader=reader),
        get_log_prompt=GetLogPrompt(reader=reader, clock=clock),
        get_day=GetDay(reader=reader, clock=clock),
        get_progress=GetProgress(reader=reader, clock=clock),
        get_week=GetWeek(reader=reader, clock=clock),
        export_journal=ExportJournal(reader=reader),
        get_settings=GetSettings(reader=reader, clock=clock),
        list_due_nudges=ListDueNudges(
            platform=platform, reader=reader, clock=clock, journal_channel_ids=journal_channel_ids
        ),
        get_timer=GetTimer(reader=reader, clock=clock),
        list_due_timers=ListDueTimers(
            platform=platform, reader=reader, clock=clock, journal_channel_ids=journal_channel_ids
        ),
    )


async def run(settings: Settings) -> None:
    async with AsyncExitStack() as cleanup:
        # The write side creates the tables, so it opens first.
        database = await Database.open(settings.database_path)
        cleanup.push_async_callback(database.close)
        reader = await SqliteJournalReader.open(settings.database_path)
        cleanup.push_async_callback(reader.close)

        client = JournalClient(journal_channel_ids=settings.journal_channel_ids)
        client.use_cases = build_use_cases(
            platform=DiscordChatPlatform(client),
            entries=SqlAlchemyEntryRepository(database.sessions),
            profiles=SqlAlchemyProfileRepository(database.sessions),
            achievements=SqlAlchemyAchievementRepository(database.sessions),
            tasks=SqlAlchemyTaskRepository(database.sessions),
            pomodoros=SqlAlchemyPomodoroRepository(database.sessions),
            reader=reader,
            clock=SystemClock(),
            journal_channel_ids=settings.journal_channel_ids,
        )
        await cleanup.enter_async_context(client)
        await client.start(settings.token)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="main.py", description="Run the interstitial journaling bot.")
    parser.add_argument(
        "--profile",
        help="read the settings in .env.PROFILE instead of .env, such as dev (see docs/Develop.md)",
    )
    args = parser.parse_args(argv)

    settings = load_settings(args.profile)
    discord.utils.setup_logging()
    log.info("Settings from %s; database %s", env_file(args.profile).name, settings.database_path.resolve())
    try:
        asyncio.run(run(settings))
    except KeyboardInterrupt:
        pass
    except OutdatedDatabase as error:
        raise SystemExit(str(error)) from None
    except discord.LoginFailure:
        raise SystemExit(
            "Discord refused the token in DISCORD_TOKEN. Copy a new one from the Bot page of the Discord "
            "Developer Portal."
        ) from None
    except discord.PrivilegedIntentsRequired:
        raise SystemExit(
            "Turn on the Server Members Intent on the Bot page of the Discord Developer Portal, then start "
            "the bot again."
        ) from None


if __name__ == "__main__":
    main()
