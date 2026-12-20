"""The use cases the Discord adapter calls, each typed by its driving port.

main.py builds the implementations and hands them to the client. Commands
change something; queries only read.
"""

from dataclasses import dataclass

from bot.core.ports.driving.commands.journaling import DeleteEntryUseCase, LogEntryUseCase
from bot.core.ports.driving.commands.pomodoro import (
    FinishTimerUseCase,
    SetPomodoroUseCase,
    StartFocusUseCase,
    StopTimerUseCase,
)
from bot.core.ports.driving.commands.settings import (
    EraseJournalUseCase,
    RecordNudgeSentUseCase,
    SetNudgesUseCase,
    SetTimezoneUseCase,
    SnoozeNudgesUseCase,
)
from bot.core.ports.driving.commands.tasks import EndTaskUseCase, StartTaskUseCase
from bot.core.ports.driving.queries.journaling import (
    GetDayUseCase,
    GetEntryReceiptUseCase,
    GetEntryUseCase,
    GetLogPromptUseCase,
)
from bot.core.ports.driving.queries.pomodoro import GetTimerUseCase, ListDueTimersUseCase
from bot.core.ports.driving.queries.review import ExportJournalUseCase, GetProgressUseCase, GetWeekUseCase
from bot.core.ports.driving.queries.settings import GetSettingsUseCase, ListDueNudgesUseCase


@dataclass(frozen=True)
class DiscordUseCases:
    # --- Commands ---
    log_entry: LogEntryUseCase  # the log forms, Break, I drifted, /log, /break, /drift, /wrap, reflections
    start_task: StartTaskUseCase  # the start form, /start
    end_task: EndTaskUseCase  # the end form, /end
    delete_entry: DeleteEntryUseCase  # the receipt's Undo
    set_timezone: SetTimezoneUseCase  # the timezone form
    set_nudges: SetNudgesUseCase  # the nudge form
    snooze_nudges: SnoozeNudgesUseCase  # Pause 2h, and a nudge's Snooze
    record_nudge_sent: RecordNudgeSentUseCase  # the nudger, after posting a nudge
    erase_journal: EraseJournalUseCase  # Erase, once confirmed
    set_pomodoro: SetPomodoroUseCase  # the pomodoro form
    start_focus: StartFocusUseCase  # Start focus, Skip the break, /focus
    stop_timer: StopTimerUseCase  # the timer card's Stop
    finish_timer: FinishTimerUseCase  # the ticker, when a timer runs out

    # --- Queries ---
    get_entry_receipt: GetEntryReceiptUseCase  # what the receipt after an entry shows
    get_entry: GetEntryUseCase  # the entry a member shares
    get_log_prompt: GetLogPromptUseCase  # what the log form reminds them of
    get_day: GetDayUseCase  # My day, /today
    get_progress: GetProgressUseCase  # Progress, /progress
    get_week: GetWeekUseCase  # My week, /week
    export_journal: ExportJournalUseCase  # Export, /export
    get_settings: GetSettingsUseCase  # the settings card and its forms
    list_due_nudges: ListDueNudgesUseCase  # the nudger, every minute
    get_timer: GetTimerUseCase  # the timer card, /focus
    list_due_timers: ListDueTimersUseCase  # the ticker, every few seconds
