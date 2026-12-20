"""The receipt a member sees right after logging: their entry, the time since the last one, and what it earned.

Seeing "42 min since your last log" at every switch is what makes time visible
to a brain that doesn't feel it passing (time blindness). The XP, level and
badges are the immediate reward that makes the next entry more likely.
"""

from bot.core.domain.errors import EntryNotFound
from bot.core.domain.rewards import level_for
from bot.core.domain.task import is_switch
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driving.queries.journaling import (
    EntryReceipt,
    GetEntryReceiptRequest,
    GetEntryReceiptUseCase,
)
from bot.core.use_cases.progress import progress_of, today_for


class GetEntryReceipt(GetEntryReceiptUseCase):
    def __init__(self, *, reader: JournalReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    async def execute(self, request: GetEntryReceiptRequest) -> EntryReceipt:
        entry = await self._reader.entry(user_id=request.user_id, entry_id=request.entry_id)
        if entry is None:
            raise EntryNotFound
        previous = await self._reader.entry_before(user_id=request.user_id, entry_id=entry.entry_id)
        profile = await self._reader.profile(request.user_id)
        timezone = profile.timezone if profile is not None else None
        today = today_for(timezone, self._clock)
        totals = await self._reader.totals(request.user_id, today=today)
        progress = progress_of(totals, today)

        # A switch is one action: the end it logged with the start counts in this receipt.
        switch_end = previous if previous is not None and is_switch(previous, entry) else None
        logged = [entry] if switch_end is None else [entry, switch_end]
        ids = {view.entry_id for view in logged}
        earned_by_entry = [record for record in await self._reader.achievements(request.user_id) if record.entry_id in ids]
        # What this entry earned, with its badges. Right after logging, the
        # level before it is the level of the XP without them.
        gained = sum(view.xp for view in logged) + sum(record.xp for record in earned_by_entry)
        switched_from = (
            await self._reader.task(user_id=request.user_id, task_id=switch_end.task_id)
            if switch_end is not None and switch_end.task_id is not None
            else None
        )
        task = (
            await self._reader.task(user_id=request.user_id, task_id=entry.task_id)
            if entry.task_id is not None
            else None
        )
        timer = await self._reader.latest_timer(request.user_id)
        return EntryReceipt(
            entry=entry,
            previous=previous,
            unlocked=tuple(record.achievement for record in earned_by_entry),
            progress=progress,
            level_up=level_for(totals.xp - gained).number < progress.level.number,
            first_ever=totals.entries == 1,
            timezone_set=timezone is not None,
            task=task,
            switched_from=switched_from,
            timer=timer if timer is not None and timer.live else None,
            pomodoro=await self._reader.pomodoro_settings(request.user_id),
        )
