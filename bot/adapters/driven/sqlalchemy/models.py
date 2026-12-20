"""The database schema, as SQLAlchemy ORM models (write side).

The write side owns the schema: Database.open creates any missing table from
these models each time the bot starts. The read side (adapters/driven/sqlite/)
reads the same tables with plain SQL, so a change here must be made there too;
tests/test_sqlite_journal_reader.py runs that SQL against these tables.

Discord IDs (snowflakes) are BIGINT: they fit in a signed 64-bit integer,
which is what both SQLite and Postgres use for BIGINT. Times are UTC, stored
without a timezone; the repositories and the reader attach UTC when reading.
"""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text as sql_text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import NEXT_STEP_MAX_LENGTH, TEXT_MAX_LENGTH, EntryKind
from bot.core.domain.nudges import DEFAULT_END_HOUR, DEFAULT_START_HOUR
from bot.core.domain.pomodoro import FOCUSES_PER_ROUND, Phase
from bot.core.domain.task import TITLE_MAX_LENGTH
from bot.core.domain.timezones import TIMEZONE_MAX_LENGTH


def _one_of(column: str, values: type[EntryKind] | type[Achievement] | type[Phase]) -> str:
    return f"{column} IN ({', '.join(repr(value.value) for value in values)})"


_KINDS_WITH_TEXT = ", ".join(repr(kind.value) for kind in EntryKind if kind.needs_text)
_KINDS_OUTSIDE_TASKS = ", ".join(repr(kind.value) for kind in EntryKind if not kind.in_task)


class Base(DeclarativeBase):
    pass


class ProfileRow(Base):
    """One row per member who has logged or changed a setting: their timezone and nudges."""

    __tablename__ = "profiles"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    timezone: Mapped[str | None] = mapped_column(String(TIMEZONE_MAX_LENGTH))  # None until they set it: UTC
    nudge_interval_minutes: Mapped[int | None] = mapped_column(Integer)  # None: nudges are off
    nudge_start_hour: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_START_HOUR, server_default=str(DEFAULT_START_HOUR)
    )
    nudge_end_hour: Mapped[int] = mapped_column(Integer, default=DEFAULT_END_HOUR, server_default=str(DEFAULT_END_HOUR))
    nudge_channel_id: Mapped[int | None] = mapped_column(BigInteger)  # the journal channel nudges go to
    last_nudged_at: Mapped[datetime | None] = mapped_column(DateTime)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime)
    ignored_nudges: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    __table_args__ = (
        CheckConstraint(
            "nudge_start_hour BETWEEN 0 AND 23 AND nudge_end_hour BETWEEN 0 AND 23", name="ck_profiles_hours"
        ),
        CheckConstraint(
            "nudge_interval_minutes IS NULL OR nudge_interval_minutes > 0", name="ck_profiles_nudge_interval"
        ),
        # Nudges that are on always have a channel to go to.
        CheckConstraint(
            "nudge_interval_minutes IS NULL OR nudge_channel_id IS NOT NULL", name="ck_profiles_nudge_channel"
        ),
        CheckConstraint("ignored_nudges >= 0", name="ck_profiles_ignored_nudges"),
    )


class TaskRow(Base):
    """One row per task a member started: the parent of the entries logged while it ran."""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("profiles.user_id"))
    guild_id: Mapped[int] = mapped_column(BigInteger)  # the journal channel's server
    channel_id: Mapped[int] = mapped_column(BigInteger)  # the journal channel it was started in
    title: Mapped[str] = mapped_column(String(TITLE_MAX_LENGTH))
    started_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)  # UTC; NULL while it runs

    __table_args__ = (
        CheckConstraint(f"length(title) BETWEEN 1 AND {TITLE_MAX_LENGTH}", name="ck_tasks_title"),
        CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="ck_tasks_ended_at"),
        # One running task per member: a second start fails here even if two arrive at once.
        Index(
            "ux_tasks_user_id_running",
            "user_id",
            unique=True,
            sqlite_where=sql_text("ended_at IS NULL"),
            postgresql_where=sql_text("ended_at IS NULL"),
        ),
        Index("ix_tasks_user_id_started_at", "user_id", "started_at"),
    )


class EntryRow(Base):
    """One row per journal entry. IDs grow with time, so they order a member's entries."""

    __tablename__ = "entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("profiles.user_id"))
    guild_id: Mapped[int] = mapped_column(BigInteger)  # the journal channel's server
    channel_id: Mapped[int] = mapped_column(BigInteger)  # the journal channel it was logged in
    kind: Mapped[str] = mapped_column(String(16))  # an EntryKind value
    text: Mapped[str | None] = mapped_column(Text)
    next_step: Mapped[str | None] = mapped_column(Text)
    mood: Mapped[int | None] = mapped_column(Integer)  # a Mood value, 1 to 5
    logged_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    local_day: Mapped[date] = mapped_column(Date)  # the member's calendar day when they logged it
    utc_offset_minutes: Mapped[int] = mapped_column(Integer)  # the member's offset then
    xp: Mapped[int] = mapped_column(Integer)
    bonuses: Mapped[str] = mapped_column(String(128), default="", server_default="")  # Bonus values, comma-separated
    # The task it was logged in; deleting the task (undoing its start) deletes its entries.
    task_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("tasks.id", ondelete="CASCADE"))

    __table_args__ = (
        CheckConstraint(_one_of("kind", EntryKind), name="ck_entries_kind"),
        CheckConstraint("mood IS NULL OR mood BETWEEN 1 AND 5", name="ck_entries_mood"),
        CheckConstraint(f"text IS NULL OR length(text) BETWEEN 1 AND {TEXT_MAX_LENGTH}", name="ck_entries_text"),
        CheckConstraint(
            f"next_step IS NULL OR length(next_step) BETWEEN 1 AND {NEXT_STEP_MAX_LENGTH}",
            name="ck_entries_next_step",
        ),
        # Notes, wrap-ups and reflections say something; breaks and drifts may be one tap.
        CheckConstraint(f"kind NOT IN ({_KINDS_WITH_TEXT}) OR text IS NOT NULL", name="ck_entries_needs_text"),
        CheckConstraint("xp >= 0", name="ck_entries_xp"),
        CheckConstraint("utc_offset_minutes BETWEEN -1440 AND 1440", name="ck_entries_utc_offset"),
        # Every log lives in a task; wrap-ups and reflections look back over a day or a week, outside any.
        CheckConstraint(
            f"(kind IN ({_KINDS_OUTSIDE_TASKS}) AND task_id IS NULL) "
            f"OR (kind NOT IN ({_KINDS_OUTSIDE_TASKS}) AND task_id IS NOT NULL)",
            name="ck_entries_task",
        ),
        # A member's day views, week, streak and totals.
        Index("ix_entries_user_id_local_day", "user_id", "local_day"),
        # A member's latest entry, for nudges.
        Index("ix_entries_user_id_logged_at", "user_id", "logged_at"),
        # A task's entries, for its counts; and CASCADE on delete.
        Index("ix_entries_task_id", "task_id"),
    )


class AchievementRow(Base):
    """A badge a member unlocked, once, by an entry, with the XP it was worth."""

    __tablename__ = "achievements"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("profiles.user_id"), primary_key=True)
    code: Mapped[str] = mapped_column(String(32), primary_key=True)  # an Achievement value
    # Deleting the entry (Undo) keeps the badge: a reward is never taken away.
    entry_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("entries.id", ondelete="SET NULL"))
    xp: Mapped[int] = mapped_column(Integer)
    unlocked_at: Mapped[datetime] = mapped_column(DateTime)  # UTC

    __table_args__ = (
        CheckConstraint(_one_of("code", Achievement), name="ck_achievements_code"),
        CheckConstraint("xp >= 0", name="ck_achievements_xp"),
        # Finding the badges an entry unlocked, for its receipt; and SET NULL on delete.
        Index("ix_achievements_entry_id", "entry_id"),
    )


class PomodoroSettingsRow(Base):
    """A member's pomodoro settings, once they have saved them: whether the start form offers it, and its lengths."""

    __tablename__ = "pomodoro_settings"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("profiles.user_id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean)
    focus_minutes: Mapped[int] = mapped_column(Integer)
    short_break_minutes: Mapped[int] = mapped_column(Integer)
    long_break_minutes: Mapped[int] = mapped_column(Integer)

    __table_args__ = (
        CheckConstraint(
            "focus_minutes > 0 AND short_break_minutes > 0 AND long_break_minutes > 0",
            name="ck_pomodoro_settings_minutes",
        ),
    )


class TimerRow(Base):
    """One row per pomodoro timer, a focus or a break, in a task. It closes when it runs out or is stopped."""

    __tablename__ = "timers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("profiles.user_id"))
    # Deleting the task (undoing its start) deletes its timers.
    task_id: Mapped[int] = mapped_column(Integer, ForeignKey("tasks.id", ondelete="CASCADE"))
    guild_id: Mapped[int] = mapped_column(BigInteger)  # the journal channel's server
    channel_id: Mapped[int] = mapped_column(BigInteger)  # the journal channel its end is announced in
    phase: Mapped[str] = mapped_column(String(16))  # a Phase value
    round: Mapped[int] = mapped_column(Integer)  # which focus of the round, or the focus a break follows
    started_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    ends_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    # UTC; NULL while it runs. A timer that ran out closes at its end, so it
    # ran its full length exactly when closed_at = ends_at.
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        CheckConstraint(_one_of("phase", Phase), name="ck_timers_phase"),
        CheckConstraint(f"round BETWEEN 1 AND {FOCUSES_PER_ROUND}", name="ck_timers_round"),
        CheckConstraint("ends_at > started_at", name="ck_timers_ends_at"),
        CheckConstraint(
            "closed_at IS NULL OR (closed_at >= started_at AND closed_at <= ends_at)", name="ck_timers_closed_at"
        ),
        # One running timer per member: a second start fails here even if two arrive at once.
        Index(
            "ux_timers_user_id_live",
            "user_id",
            unique=True,
            sqlite_where=sql_text("closed_at IS NULL"),
            postgresql_where=sql_text("closed_at IS NULL"),
        ),
        # A task's focuses, for its counts; and CASCADE on delete.
        Index("ix_timers_task_id", "task_id"),
        # A member's latest timer.
        Index("ix_timers_user_id_started_at", "user_id", "started_at"),
    )
