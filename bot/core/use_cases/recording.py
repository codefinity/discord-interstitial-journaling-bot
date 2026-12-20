"""What the commands that log share (LogEntry, StartTask, EndTask): stamping, rewarding and saving an entry.

An entry is stamped with the time from the Clock and the member's calendar day
and UTC offset at that moment, earns its XP at once (more if it follows a
pomodoro focus), and, once saved, unlocks any badge it reaches. Only commands
use this module: it uses the write side.
"""

from dataclasses import dataclass
from datetime import datetime

from bot.core.domain.achievements import ACHIEVEMENTS, JournalActivity, Metrics, newly_unlocked
from bot.core.domain.entry import Entry, EntryKind, Mood, NewEntry
from bot.core.domain.profile import Profile
from bot.core.domain.rewards import award_xp
from bot.core.domain.streaks import streak_of
from bot.core.domain.timezones import local_time, utc_offset_minutes
from bot.core.ports.driven.achievement_repository import AchievementRepository
from bot.core.ports.driven.chat_platform import ChannelInfo
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.entry_repository import EntryRepository
from bot.core.ports.driven.pomodoro_repository import PomodoroRepository
from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.use_cases.timers import TimerKeeper


@dataclass(frozen=True)
class Draft:
    """An entry ready to save, with what deciding its badges needs once it is saved."""

    entry: NewEntry
    profile: Profile
    previous: Entry | None
    """The member's entry before it, or None if it is their first."""
    local_hour: int


class EntryRecorder:
    def __init__(
        self,
        *,
        entries: EntryRepository,
        profiles: ProfileRepository,
        achievements: AchievementRepository,
        pomodoros: PomodoroRepository,
        clock: Clock,
    ) -> None:
        self._entries = entries
        self._profiles = profiles
        self._achievements = achievements
        self._timers = TimerKeeper(pomodoros=pomodoros)
        self._clock = clock

    async def draft(
        self,
        *,
        user_id: int,
        channel: ChannelInfo,
        kind: EntryKind,
        text: str | None,
        next_step: str | None,
        mood: Mood | None,
        task_id: int | None,
        task_started_at: datetime | None = None,
        at: datetime | None = None,
    ) -> Draft:
        """The entry as logged now (or at, for a switch's start), with its XP. It creates the member's profile if needed.

        The text and next step must already be clean. task_started_at is when
        the task an end entry ends was started.
        """
        profile = await self._profiles.get_or_create(user_id)
        now = at or self._clock.now()
        local_now = local_time(now, profile.timezone)
        today = local_now.date()
        previous = await self._entries.latest(user_id)
        award = award_xp(
            kind=kind,
            has_next_step=next_step is not None,
            has_mood=mood is not None,
            logged_at=now,
            local_day=today,
            previous=previous,
            task_started_at=task_started_at,
            focus_done=await self._timers.focus_done_since(
                user_id, since=previous.logged_at if previous is not None else None, now=now
            ),
        )
        entry = NewEntry(
            user_id=user_id,
            guild_id=channel.guild_id,
            channel_id=channel.channel_id,
            kind=kind,
            text=text,
            next_step=next_step,
            mood=mood,
            logged_at=now,
            local_day=today,
            utc_offset_minutes=utc_offset_minutes(now, profile.timezone),
            xp=award.points,
            bonuses=award.bonuses,
            task_id=task_id,
        )
        return Draft(entry=entry, profile=profile, previous=previous, local_hour=local_now.hour)

    async def saved(self, draft: Draft, entry_id: int) -> None:
        """The entry was saved under this ID: reset the member's nudges and unlock the badges it reached."""
        entry = draft.entry
        # Logging is the answer to every nudge: they go back to the chosen interval.
        if draft.profile.ignored_nudges:
            await self._profiles.reset_ignored_nudges(entry.user_id)

        counts = await self._entries.counts(entry.user_id, day=entry.local_day)
        activity = JournalActivity(
            metrics=Metrics(
                entries=counts.entries,
                next_steps=counts.next_steps,
                drifts=counts.drifts,
                streak=streak_of(counts.active_days, entry.local_day).current,
                entries_today=counts.entries_on_day,
            ),
            wraps=counts.wraps,
            reflections=counts.reflections,
            kind=entry.kind,
            local_hour=draft.local_hour,
            days_away=(entry.local_day - draft.previous.local_day).days if draft.previous is not None else None,
        )
        already = await self._achievements.unlocked(entry.user_id)
        for achievement in newly_unlocked(activity, already):
            # If another entry logged at the same moment unlocked it first, it stays theirs.
            await self._achievements.unlock(
                user_id=entry.user_id,
                achievement=achievement,
                entry_id=entry_id,
                xp=ACHIEVEMENTS[achievement].xp,
                at=entry.logged_at,
            )
