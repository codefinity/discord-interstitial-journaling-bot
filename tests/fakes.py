"""Fake driven ports, for testing use cases without Discord, a database, or the real clock."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import Entry, EntryKind, Mood, NewEntry
from bot.core.domain.nudges import NudgeSettings
from bot.core.domain.pomodoro import POMODORO_DEFAULTS, Phase, PomodoroSettings, Timer, ran_full_length
from bot.core.domain.profile import Profile
from bot.core.domain.rewards import Bonus
from bot.core.domain.task import Task
from bot.core.ports.driven.achievement_repository import AchievementRepository
from bot.core.ports.driven.chat_platform import ChannelInfo, ChatPlatform
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.entry_repository import EntryCounts, EntryRepository
from bot.core.ports.driven.journal_reader import (
    AchievementRecord,
    JournalReader,
    JournalTotals,
    LiveTimerRecord,
    NudgeCandidate,
    ProfileRecord,
)
from bot.core.ports.driven.pomodoro_repository import PomodoroRepository
from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.ports.driven.task_repository import TaskRepository
from bot.core.ports.driving.queries.journaling import EntryView, TaskView, TimerView

GUILD_ID = 1
OTHER_GUILD_ID = 2
CHANNEL_ID = 10  # a journal channel everyone can see
OTHER_CHANNEL_ID = 11  # another journal channel in the same server
HIDDEN_CHANNEL_ID = 12  # a journal channel MEMBER cannot see
GONE_CHANNEL_ID = 13  # a journal channel in .env that the bot cannot see (deleted)
ELSEWHERE_CHANNEL_ID = 30  # a journal channel in OTHER_GUILD, where MEMBER is not
PLAIN_CHANNEL_ID = 20  # a text channel that is not a journal channel
JOURNAL_CHANNEL_IDS = frozenset({CHANNEL_ID, OTHER_CHANNEL_ID, HIDDEN_CHANNEL_ID, GONE_CHANNEL_ID, ELSEWHERE_CHANNEL_ID})

MEMBER_ID = 100
OTHER_MEMBER_ID = 101
STRANGER_ID = 999  # in no server the bot is in

# A Saturday morning, UTC.
START = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)


class FakeClock(Clock):
    def __init__(self, now: datetime = START) -> None:
        self.current = now

    def now(self) -> datetime:
        return self.current

    def advance(self, **kwargs: float) -> None:
        self.current += timedelta(**kwargs)


class FakeChatPlatform(ChatPlatform):
    """Discord as a few collections: the text channels the bot sees, who is in each server, and who sees what."""

    def __init__(self) -> None:
        self.channels: dict[int, ChannelInfo] = {
            CHANNEL_ID: ChannelInfo(CHANNEL_ID, GUILD_ID, "journal"),
            OTHER_CHANNEL_ID: ChannelInfo(OTHER_CHANNEL_ID, GUILD_ID, "focus-room"),
            HIDDEN_CHANNEL_ID: ChannelInfo(HIDDEN_CHANNEL_ID, GUILD_ID, "staff-journal"),
            ELSEWHERE_CHANNEL_ID: ChannelInfo(ELSEWHERE_CHANNEL_ID, OTHER_GUILD_ID, "journal"),
            PLAIN_CHANNEL_ID: ChannelInfo(PLAIN_CHANNEL_ID, GUILD_ID, "general"),
        }
        self.members: dict[int, set[int]] = {GUILD_ID: {MEMBER_ID, OTHER_MEMBER_ID}, OTHER_GUILD_ID: {OTHER_MEMBER_ID}}
        self.hidden_from: dict[int, set[int]] = {HIDDEN_CHANNEL_ID: {MEMBER_ID}}

    async def get_text_channel(self, channel_id):
        return self.channels.get(channel_id)

    async def can_view_channel(self, *, guild_id, channel_id, user_id):
        channel = self.channels.get(channel_id)
        return (
            user_id in self.members.get(guild_id, set())
            and channel is not None
            and channel.guild_id == guild_id
            and user_id not in self.hidden_from.get(channel_id, set())
        )


class FakeStore(
    EntryRepository, ProfileRepository, AchievementRepository, TaskRepository, PomodoroRepository, JournalReader
):
    """The database as dictionaries, behind both the write side's ports and the read side's."""

    def __init__(self) -> None:
        self.entries: dict[int, NewEntry] = {}
        self.profiles: dict[int, Profile] = {}
        self.badges: dict[tuple[int, Achievement], tuple[int | None, int, datetime]] = {}  # -> entry, xp, when
        self.tasks: dict[int, Task] = {}
        self.pomodoros: dict[int, PomodoroSettings] = {}
        self.timers: dict[int, Timer] = {}
        self._last_id = 0
        self._last_task_id = 0
        self._last_timer_id = 0

    # --- Write side: entries ---

    async def add(self, entry):
        assert entry.user_id in self.profiles, "the database refuses an entry without a profile"
        self._last_id += 1
        self.entries[self._last_id] = entry
        return self._last_id

    async def get(self, entry_id):
        entry = self.entries.get(entry_id)
        return _entity(entry_id, entry) if entry is not None else None

    async def latest(self, user_id):
        mine = self._ids_of(user_id)
        return _entity(mine[-1], self.entries[mine[-1]]) if mine else None

    async def delete(self, entry_id):
        if self.entries.pop(entry_id, None) is None:
            return False
        for key, (badge_entry, xp, at) in list(self.badges.items()):
            if badge_entry == entry_id:
                self.badges[key] = (None, xp, at)
        return True

    # --- Write side: tasks ---

    async def running(self, user_id):
        return next((task for task in self.tasks.values() if task.user_id == user_id and task.running), None)

    async def start(self, task, entry):
        assert task.user_id in self.profiles, "the database refuses a task without a profile"
        if await self.running(task.user_id) is not None:
            return None  # the unique index on a member's running task
        self._last_task_id += 1
        self.tasks[self._last_task_id] = Task(
            task_id=self._last_task_id,
            user_id=task.user_id,
            title=task.title,
            started_at=task.started_at,
            ended_at=None,
        )
        return await self.add(replace(entry, task_id=self._last_task_id))

    async def end(self, task_id, entry):
        task = self.tasks.get(task_id)
        if task is None or not task.running:
            return None
        self.tasks[task_id] = replace(task, ended_at=entry.logged_at)
        return await self.add(replace(entry, task_id=task_id))

    async def count_entries(self, task_id):
        return sum(1 for entry in self.entries.values() if entry.task_id == task_id)

    async def delete_task(self, task_id):
        if self.tasks.pop(task_id, None) is None:
            return False
        for entry_id in [i for i, entry in self.entries.items() if entry.task_id == task_id]:
            await self.delete(entry_id)  # ON DELETE CASCADE
        for timer_id in [i for i, timer in self.timers.items() if timer.task_id == task_id]:
            del self.timers[timer_id]  # ON DELETE CASCADE
        return True

    async def reopen(self, task_id, *, end_entry_id):
        task = self.tasks.get(task_id)
        end = self.entries.get(end_entry_id)
        if task is None or end is None or end.task_id != task_id or await self.running(task.user_id) is not None:
            return False
        await self.delete(end_entry_id)
        self.tasks[task_id] = replace(task, ended_at=None)
        return True

    async def counts(self, user_id, *, day):
        mine = [self.entries[i] for i in self._ids_of(user_id)]
        return EntryCounts(
            entries=len(mine),
            next_steps=sum(1 for e in mine if e.next_step is not None),
            drifts=sum(1 for e in mine if e.kind is EntryKind.DRIFT),
            wraps=sum(1 for e in mine if e.kind is EntryKind.WRAP),
            reflections=sum(1 for e in mine if e.kind is EntryKind.REFLECT),
            entries_on_day=sum(1 for e in mine if e.local_day == day),
            active_days=tuple(sorted({e.local_day for e in mine})),
        )

    # --- Write side: profiles ---

    async def get_or_create(self, user_id):
        return self.profiles.setdefault(user_id, Profile(user_id=user_id))

    async def save_timezone(self, user_id, timezone):
        self.profiles[user_id] = replace(await self.get_or_create(user_id), timezone=timezone)

    async def save_nudges(self, user_id, settings, *, channel_id, now):
        self.profiles[user_id] = replace(
            await self.get_or_create(user_id),
            nudges=settings,
            nudge_channel_id=channel_id,
            last_nudged_at=now,
            snoozed_until=None,
            ignored_nudges=0,
        )

    async def record_nudge(self, user_id, *, at):
        if user_id in self.profiles:
            profile = self.profiles[user_id]
            self.profiles[user_id] = replace(profile, last_nudged_at=at, ignored_nudges=profile.ignored_nudges + 1)

    async def reset_ignored_nudges(self, user_id):
        if user_id in self.profiles:
            self.profiles[user_id] = replace(self.profiles[user_id], ignored_nudges=0)

    async def snooze(self, user_id, *, until):
        self.profiles[user_id] = replace(await self.get_or_create(user_id), snoozed_until=until)

    async def erase(self, user_id):
        for entry_id in self._ids_of(user_id):
            del self.entries[entry_id]
        for task_id in [i for i, task in self.tasks.items() if task.user_id == user_id]:
            del self.tasks[task_id]
        for key in [key for key in self.badges if key[0] == user_id]:
            del self.badges[key]
        for timer_id in [i for i, timer in self.timers.items() if timer.user_id == user_id]:
            del self.timers[timer_id]
        self.pomodoros.pop(user_id, None)
        self.profiles.pop(user_id, None)

    # --- Write side: pomodoro ---

    async def get_pomodoro(self, user_id):
        return self.pomodoros.get(user_id, POMODORO_DEFAULTS)

    async def save_pomodoro(self, user_id, settings):
        await self.get_or_create(user_id)
        self.pomodoros[user_id] = settings

    async def live_timer(self, user_id):
        return next((t for t in self.timers.values() if t.user_id == user_id and t.live), None)

    async def start_timer(self, timer):
        assert timer.user_id in self.profiles, "the database refuses a timer without a profile"
        assert timer.task_id in self.tasks, "the database refuses a timer without its task"
        if await self.live_timer(timer.user_id) is not None:
            return None  # the unique index on a member's running timer
        self._last_timer_id += 1
        self.timers[self._last_timer_id] = Timer(timer_id=self._last_timer_id, closed_at=None, **vars(timer))
        return self._last_timer_id

    async def close_timer(self, timer_id, *, at):
        timer = self.timers.get(timer_id)
        if timer is None or not timer.live:
            return False
        assert timer.started_at <= at <= timer.ends_at, "the database refuses a timer closed outside its time"
        self.timers[timer_id] = replace(timer, closed_at=at)
        return True

    async def completed_focuses(self, task_id):
        return sum(1 for t in self.timers.values() if t.task_id == task_id and _completed_focus(t))

    async def last_focus_completed_at(self, user_id):
        return max((t.ends_at for t in self.timers.values() if t.user_id == user_id and _completed_focus(t)), default=None)

    # --- Write side: badges ---

    async def unlocked(self, user_id):
        return {achievement for (owner, achievement) in self.badges if owner == user_id}

    async def unlock(self, *, user_id, achievement, entry_id, xp, at):
        if (user_id, achievement) in self.badges:
            return False
        self.badges[(user_id, achievement)] = (entry_id, xp, at)
        return True

    # --- Read side ---

    async def entry(self, *, user_id, entry_id):
        entry = self.entries.get(entry_id)
        return self._view(entry_id) if entry is not None and entry.user_id == user_id else None

    async def entry_before(self, *, user_id, entry_id):
        before = [i for i in self._ids_of(user_id) if i < entry_id]
        return self._view(before[-1]) if before else None

    async def latest_entry(self, user_id):
        mine = self._ids_of(user_id)
        return self._view(mine[-1]) if mine else None

    async def entries_between(self, user_id, first_day, last_day):
        return [self._view(i) for i in self._ids_of(user_id) if first_day <= self.entries[i].local_day <= last_day]

    async def all_entries(self, user_id):
        return [self._view(i) for i in self._ids_of(user_id)]

    async def running_task(self, user_id):
        task = await self.running(user_id)
        return self._task_view(task.task_id) if task is not None else None

    async def task(self, *, user_id, task_id):
        task = self.tasks.get(task_id)
        return self._task_view(task_id) if task is not None and task.user_id == user_id else None

    async def recent_task_titles(self, user_id, *, limit):
        mine = sorted(
            (task for task in self.tasks.values() if task.user_id == user_id),
            key=lambda task: (task.started_at, task.task_id),
            reverse=True,
        )
        return list(dict.fromkeys(task.title for task in mine))[:limit]

    async def achievements(self, user_id):
        records = [
            AchievementRecord(achievement=a, unlocked_at=at, entry_id=entry_id, xp=xp)
            for (owner, a), (entry_id, xp, at) in self.badges.items()
            if owner == user_id
        ]
        return sorted(records, key=lambda r: (r.unlocked_at, r.entry_id or 0, r.achievement.value))

    async def totals(self, user_id, *, today):
        mine = [self.entries[i] for i in self._ids_of(user_id)]
        badge_xp = sum(xp for (owner, _), (_, xp, _) in self.badges.items() if owner == user_id)
        return JournalTotals(
            entries=len(mine),
            xp=sum(e.xp for e in mine) + badge_xp,
            next_steps=sum(1 for e in mine if e.next_step is not None),
            drifts=sum(1 for e in mine if e.kind is EntryKind.DRIFT),
            breaks=sum(1 for e in mine if e.kind is EntryKind.BREAK),
            active_days=tuple(sorted({e.local_day for e in mine})),
            entries_today=sum(1 for e in mine if e.local_day == today),
            tasks_done=sum(1 for e in mine if e.kind is EntryKind.END),
            focuses=sum(1 for t in self.timers.values() if t.user_id == user_id and _completed_focus(t)),
        )

    async def profile(self, user_id):
        profile = self.profiles.get(user_id)
        return _record(profile) if profile is not None else None

    async def nudge_candidates(self):
        return [
            NudgeCandidate(
                user_id=user_id,
                profile=_record(profile),
                last_entry_at=max((self.entries[i].logged_at for i in self._ids_of(user_id)), default=None),
                timer_running=any(t.user_id == user_id and t.live for t in self.timers.values()),
            )
            for user_id, profile in sorted(self.profiles.items())
            if profile.nudges.enabled
        ]

    async def pomodoro_settings(self, user_id):
        return self.pomodoros.get(user_id, POMODORO_DEFAULTS)

    async def latest_timer(self, user_id, *, phase=None):
        mine = [i for i, t in self.timers.items() if t.user_id == user_id and (phase is None or t.phase is phase)]
        return _timer_view(self.timers[max(mine)]) if mine else None

    async def live_timers(self):
        live = sorted((t for t in self.timers.values() if t.live), key=lambda t: (t.ends_at, t.timer_id))
        return [LiveTimerRecord(user_id=t.user_id, timer=_timer_view(t)) for t in live]

    async def focus_counts(self, user_id):
        counts: dict[int, int] = {}
        for timer in self.timers.values():
            if timer.user_id == user_id and _completed_focus(timer):
                counts[timer.task_id] = counts.get(timer.task_id, 0) + 1
        return counts

    def _ids_of(self, user_id: int) -> list[int]:
        return sorted(i for i, entry in self.entries.items() if entry.user_id == user_id)

    def _view(self, entry_id: int) -> EntryView:
        entry = self.entries[entry_id]
        task = self.tasks.get(entry.task_id) if entry.task_id is not None else None
        return replace(_view(entry_id, entry), task_title=task.title if task is not None else None)

    def _task_view(self, task_id: int) -> TaskView:
        task = self.tasks[task_id]
        mine = [(i, e) for i, e in sorted(self.entries.items()) if e.task_id == task_id]
        steps = [e.next_step for _, e in mine if e.next_step is not None and e.kind is not EntryKind.END]
        return TaskView(
            task_id=task_id,
            title=task.title,
            started_at=task.started_at,
            ended_at=task.ended_at,
            moments=sum(1 for _, e in mine if e.kind is EntryKind.NOTE),
            breaks=sum(1 for _, e in mine if e.kind is EntryKind.BREAK),
            drifts=sum(1 for _, e in mine if e.kind is EntryKind.DRIFT),
            next_step=steps[-1] if steps else None,
            focuses=sum(1 for t in self.timers.values() if t.task_id == task_id and _completed_focus(t)),
        )


def _completed_focus(timer: Timer) -> bool:
    return timer.phase is Phase.FOCUS and ran_full_length(ends_at=timer.ends_at, closed_at=timer.closed_at)


def _timer_view(timer: Timer) -> TimerView:
    return TimerView(
        timer_id=timer.timer_id,
        task_id=timer.task_id,
        channel_id=timer.channel_id,
        phase=timer.phase,
        round=timer.round,
        started_at=timer.started_at,
        ends_at=timer.ends_at,
        closed_at=timer.closed_at,
    )


def _entity(entry_id: int, entry: NewEntry) -> Entry:
    return Entry(
        entry_id=entry_id,
        user_id=entry.user_id,
        kind=entry.kind,
        text=entry.text,
        next_step=entry.next_step,
        mood=entry.mood,
        logged_at=entry.logged_at,
        local_day=entry.local_day,
        task_id=entry.task_id,
    )


def _view(entry_id: int, entry: NewEntry) -> EntryView:
    return EntryView(
        entry_id=entry_id,
        channel_id=entry.channel_id,
        kind=entry.kind,
        text=entry.text,
        next_step=entry.next_step,
        mood=entry.mood,
        logged_at=entry.logged_at,
        local_day=entry.local_day,
        utc_offset_minutes=entry.utc_offset_minutes,
        xp=entry.xp,
        bonuses=entry.bonuses,
        task_id=entry.task_id,
    )


def _record(profile: Profile) -> ProfileRecord:
    return ProfileRecord(
        timezone=profile.timezone,
        nudges=profile.nudges,
        nudge_channel_id=profile.nudge_channel_id,
        last_nudged_at=profile.last_nudged_at,
        snoozed_until=profile.snoozed_until,
        ignored_nudges=profile.ignored_nudges,
    )


def put_entry(
    store: FakeStore,
    *,
    user_id: int = MEMBER_ID,
    kind: EntryKind = EntryKind.NOTE,
    text: str | None = "Did a thing",
    next_step: str | None = None,
    mood: Mood | None = None,
    at: datetime = START,
    day: date | None = None,
    offset_minutes: int = 0,
    xp: int = 10,
    bonuses: tuple[Bonus, ...] = (),
    task_id: int | None = None,
) -> int:
    """Put an entry straight in the store, as if logged at that time, and return its ID.

    A moment, a break or a drift goes in the member's running task, or in a new
    one (with no start entry) if none runs, unless task_id names one.
    """
    store.profiles.setdefault(user_id, Profile(user_id=user_id))
    if task_id is None and kind.in_task:
        running = next((t for t in store.tasks.values() if t.user_id == user_id and t.running), None)
        task_id = running.task_id if running is not None else put_task(store, user_id=user_id, at=at)
    store._last_id += 1
    store.entries[store._last_id] = NewEntry(
        user_id=user_id,
        guild_id=GUILD_ID,
        channel_id=CHANNEL_ID,
        kind=kind,
        text=text if kind.needs_text or text is not None else None,
        next_step=next_step,
        mood=mood,
        logged_at=at,
        local_day=day or at.date(),
        utc_offset_minutes=offset_minutes,
        xp=xp,
        bonuses=bonuses,
        task_id=task_id,
    )
    return store._last_id


def put_task(
    store: FakeStore,
    *,
    user_id: int = MEMBER_ID,
    title: str = "Write the report",
    at: datetime = START,
    ended_at: datetime | None = None,
) -> int:
    """Put a task straight in the store, without its start entry, and return its ID: running unless ended_at."""
    store._last_task_id += 1
    store.tasks[store._last_task_id] = Task(
        task_id=store._last_task_id, user_id=user_id, title=title, started_at=at, ended_at=ended_at
    )
    return store._last_task_id


def nudges_every(minutes: int | None, start_hour: int = 9, end_hour: int = 18) -> NudgeSettings:
    return NudgeSettings(interval_minutes=minutes, start_hour=start_hour, end_hour=end_hour)
