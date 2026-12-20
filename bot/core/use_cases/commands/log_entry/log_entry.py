"""A member logs a moment between tasks (or a break, a drift, a day's wrap-up, a weekly reflection).

The entry is stamped with the time and the member's own calendar day, earns
its XP at once, and unlocks any badge it reaches.
"""

from bot.core.domain.achievements import ACHIEVEMENTS, JournalActivity, Metrics, newly_unlocked
from bot.core.domain.entry import NewEntry, clean_next_step, clean_text
from bot.core.domain.rewards import award_xp
from bot.core.domain.streaks import streak_of
from bot.core.domain.timezones import local_time, utc_offset_minutes
from bot.core.ports.driven.achievement_repository import AchievementRepository
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.entry_repository import EntryRepository
from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.ports.driving.commands.journaling import LogEntryRequest, LogEntryUseCase
from bot.core.use_cases.access import require_journal_channel, require_viewer


class LogEntry(LogEntryUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        entries: EntryRepository,
        profiles: ProfileRepository,
        achievements: AchievementRepository,
        clock: Clock,
        journal_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._entries = entries
        self._profiles = profiles
        self._achievements = achievements
        self._clock = clock
        self._journal_channel_ids = journal_channel_ids

    async def execute(self, request: LogEntryRequest) -> int:
        channel = await require_journal_channel(self._platform, self._journal_channel_ids, request.channel_id)
        await require_viewer(self._platform, channel, request.user_id)
        text = clean_text(request.text, required=request.kind.needs_text)
        next_step = clean_next_step(request.next_step)

        profile = await self._profiles.get_or_create(request.user_id)
        now = self._clock.now()
        local_now = local_time(now, profile.timezone)
        today = local_now.date()
        previous = await self._entries.latest(request.user_id)
        award = award_xp(
            kind=request.kind,
            has_next_step=next_step is not None,
            has_mood=request.mood is not None,
            logged_at=now,
            local_day=today,
            previous=previous,
        )
        entry_id = await self._entries.add(
            NewEntry(
                user_id=request.user_id,
                guild_id=channel.guild_id,
                channel_id=channel.channel_id,
                kind=request.kind,
                text=text,
                next_step=next_step,
                mood=request.mood,
                logged_at=now,
                local_day=today,
                utc_offset_minutes=utc_offset_minutes(now, profile.timezone),
                xp=award.points,
                bonuses=award.bonuses,
            )
        )
        # Logging is the answer to every nudge: they go back to the chosen interval.
        if profile.ignored_nudges:
            await self._profiles.reset_ignored_nudges(request.user_id)

        counts = await self._entries.counts(request.user_id, day=today)
        activity = JournalActivity(
            metrics=Metrics(
                entries=counts.entries,
                next_steps=counts.next_steps,
                drifts=counts.drifts,
                streak=streak_of(counts.active_days, today).current,
                entries_today=counts.entries_on_day,
            ),
            wraps=counts.wraps,
            reflections=counts.reflections,
            kind=request.kind,
            local_hour=local_now.hour,
            days_away=(today - previous.local_day).days if previous is not None else None,
        )
        already = await self._achievements.unlocked(request.user_id)
        for achievement in newly_unlocked(activity, already):
            # If another entry logged at the same moment unlocked it first, it stays theirs.
            await self._achievements.unlock(
                user_id=request.user_id,
                achievement=achievement,
                entry_id=entry_id,
                xp=ACHIEVEMENTS[achievement].xp,
                at=now,
            )
        return entry_id
