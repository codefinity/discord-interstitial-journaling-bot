"""The pomodoro timer: its settings, focuses and breaks in a task, how the journal stops and rewards them."""

import asyncio
from datetime import timedelta

import pytest

from bot.core.domain.entry import EntryKind
from bot.core.domain.errors import CannotViewChannel, InvalidPomodoroSettings, NoTaskRunning, NotAJournalChannel
from bot.core.domain.pomodoro import (
    FOCUSES_PER_ROUND,
    LATE_LIMIT,
    POMODORO_DEFAULTS,
    Phase,
    PomodoroSettings,
    Timer,
    break_after,
    check_pomodoro_settings,
    closing_time,
    focus_round,
    focus_timer,
    is_late,
    ran_full_length,
)
from bot.core.domain.rewards import BASE_XP, BONUS_XP, Bonus, award_xp
from bot.core.ports.driving.commands.journaling import DeleteEntryRequest, LogEntryRequest
from bot.core.ports.driving.commands.pomodoro import (
    FinishTimerRequest,
    SetPomodoroRequest,
    StartFocusRequest,
    StopTimerRequest,
)
from bot.core.ports.driving.commands.settings import EraseJournalRequest, SetNudgesRequest
from bot.core.ports.driving.commands.tasks import EndTaskRequest, StartTaskRequest
from bot.core.ports.driving.queries.journaling import GetEntryReceiptRequest, GetLogPromptRequest
from bot.core.ports.driving.queries.pomodoro import GetTimerRequest, ListDueTimersRequest
from bot.core.ports.driving.queries.review import ExportJournalRequest, GetProgressRequest
from bot.core.ports.driving.queries.settings import GetSettingsRequest, ListDueNudgesRequest
from tests.fakes import (
    CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
    PLAIN_CHANNEL_ID,
    START,
)

FOCUS = timedelta(minutes=25)
SHORT = timedelta(minutes=5)


def run(use_case, request):
    return asyncio.run(use_case.execute(request))


def start(use_cases, title="Write the report", *, focus=False, ending_task_id=None, user_id=MEMBER_ID):
    request = StartTaskRequest(user_id, CHANNEL_ID, title, focus=focus, ending_task_id=ending_task_id)
    return run(use_cases.start_task, request)


def focus(use_cases, *, user_id=MEMBER_ID, channel_id=CHANNEL_ID):
    return run(use_cases.start_focus, StartFocusRequest(user_id, channel_id))


def finish(use_cases, timer_id, user_id=MEMBER_ID):
    return run(use_cases.finish_timer, FinishTimerRequest(user_id, timer_id))


def log(use_cases, kind=EntryKind.NOTE, text="Outline done"):
    return run(use_cases.log_entry, LogEntryRequest(MEMBER_ID, CHANNEL_ID, kind, text=text))


def turn_on(use_cases, focus_minutes=25, short=5, long=15, *, enabled=True, user_id=MEMBER_ID):
    run(use_cases.set_pomodoro, SetPomodoroRequest(user_id, enabled, focus_minutes, short, long))


def status(use_cases):
    return run(use_cases.get_timer, GetTimerRequest(MEMBER_ID))


def running_task_id(store):
    return next(task.task_id for task in store.tasks.values() if task.running)


def timer(store, timer_id):
    return store.timers[timer_id]


# --- The rules ------------------------------------------------------------------------------


def a_timer(*, phase=Phase.FOCUS, round=1, minutes=25, closed_at=None):
    return Timer(1, MEMBER_ID, 7, GUILD_ID, CHANNEL_ID, phase, round, START, START + timedelta(minutes=minutes), closed_at)


def test_focuses_count_up_through_the_round_and_start_again_after_the_long_break():
    assert [focus_round(done) for done in range(9)] == [1, 2, 3, 4, 1, 2, 3, 4, 1]


def test_a_focus_lasts_the_chosen_length():
    timer = focus_timer(
        PomodoroSettings(focus_minutes=50), user_id=1, task_id=2, guild_id=3, channel_id=4, completed_focuses=5, at=START
    )
    assert (timer.phase, timer.round, timer.started_at, timer.ends_at) == (
        Phase.FOCUS, 2, START, START + timedelta(minutes=50)
    )


@pytest.mark.parametrize(
    ("round", "phase", "minutes"),
    [(1, Phase.SHORT_BREAK, 3), (3, Phase.SHORT_BREAK, 3), (FOCUSES_PER_ROUND, Phase.LONG_BREAK, 30)],
)
def test_a_break_follows_from_the_moment_the_focus_ended(round, phase, minutes):
    settings = PomodoroSettings(short_break_minutes=3, long_break_minutes=30)
    ended = a_timer(round=round)
    following = break_after(ended, settings)
    assert (following.phase, following.round, following.started_at) == (phase, round, ended.ends_at)
    assert following.ends_at == ended.ends_at + timedelta(minutes=minutes)


def test_a_timer_closed_after_its_end_closes_at_its_end():
    timer = a_timer()
    assert closing_time(timer, START + timedelta(minutes=10)) == START + timedelta(minutes=10)
    assert closing_time(timer, START + timedelta(hours=3)) == timer.ends_at


def test_only_a_timer_closed_at_its_end_ran_its_full_length():
    ends = START + FOCUS
    assert ran_full_length(ends_at=ends, closed_at=ends)
    assert not ran_full_length(ends_at=ends, closed_at=ends - timedelta(seconds=1))
    assert not ran_full_length(ends_at=ends, closed_at=None)


def test_a_timer_noticed_long_after_it_ended_is_late():
    assert not is_late(START, START + LATE_LIMIT)
    assert is_late(START, START + LATE_LIMIT + timedelta(seconds=1))


@pytest.mark.parametrize(
    "settings",
    [PomodoroSettings(focus_minutes=24), PomodoroSettings(short_break_minutes=4), PomodoroSettings(long_break_minutes=0)],
)
def test_only_the_lengths_offered_are_accepted(settings):
    with pytest.raises(InvalidPomodoroSettings):
        check_pomodoro_settings(settings)
    assert check_pomodoro_settings(POMODORO_DEFAULTS) == POMODORO_DEFAULTS


def test_saying_what_a_focus_got_done_earns_a_bonus():
    for kind in (EntryKind.NOTE, EntryKind.END):
        award = award_xp(
            kind=kind, has_next_step=False, has_mood=False, logged_at=START, local_day=START.date(), previous=None,
            focus_done=True,
        )
        assert Bonus.FOCUS in award.bonuses
    award = award_xp(
        kind=EntryKind.DRIFT, has_next_step=False, has_mood=False, logged_at=START, local_day=START.date(),
        previous=None, focus_done=True,
    )
    assert Bonus.FOCUS not in award.bonuses


# --- Settings -------------------------------------------------------------------------------


def test_the_timer_is_off_until_a_member_turns_it_on(use_cases, store):
    assert run(use_cases.get_settings, GetSettingsRequest(MEMBER_ID)).pomodoro == POMODORO_DEFAULTS
    turn_on(use_cases, 50, 10, 30)
    assert run(use_cases.get_settings, GetSettingsRequest(MEMBER_ID)).pomodoro == PomodoroSettings(True, 50, 10, 30)
    assert MEMBER_ID in store.profiles
    assert run(use_cases.get_settings, GetSettingsRequest(OTHER_MEMBER_ID)).pomodoro == POMODORO_DEFAULTS


def test_lengths_not_offered_are_refused(use_cases, store):
    with pytest.raises(InvalidPomodoroSettings):
        turn_on(use_cases, 26)
    assert store.pomodoros == {}


def test_the_start_form_learns_whether_to_offer_the_timer(use_cases):
    assert not run(use_cases.get_log_prompt, GetLogPromptRequest(MEMBER_ID)).pomodoro.enabled
    turn_on(use_cases)
    assert run(use_cases.get_log_prompt, GetLogPromptRequest(MEMBER_ID)).pomodoro.enabled


# --- Focusing -------------------------------------------------------------------------------


def test_a_focus_needs_a_running_task(use_cases, store):
    with pytest.raises(NoTaskRunning):
        focus(use_cases)
    assert store.timers == {}


@pytest.mark.parametrize(
    ("channel_id", "error"),
    [(PLAIN_CHANNEL_ID, NotAJournalChannel), (HIDDEN_CHANNEL_ID, CannotViewChannel)],
)
def test_a_focus_is_started_in_a_journal_channel_the_member_sees(use_cases, store, channel_id, error):
    start(use_cases)
    with pytest.raises(error):
        focus(use_cases, channel_id=channel_id)


def test_a_focus_runs_the_members_length_in_their_task(use_cases, store, clock):
    start(use_cases)
    turn_on(use_cases, 15)
    clock.advance(minutes=2)
    started = timer(store, focus(use_cases, channel_id=OTHER_CHANNEL_ID))
    assert (started.phase, started.round, started.task_id, started.channel_id) == (
        Phase.FOCUS, 1, running_task_id(store), OTHER_CHANNEL_ID
    )
    assert (started.started_at, started.ends_at) == (clock.now(), clock.now() + timedelta(minutes=15))


def test_the_timer_works_with_the_classic_lengths_even_when_not_offered(use_cases, store):
    start(use_cases)
    started = timer(store, focus(use_cases))
    assert started.ends_at - started.started_at == FOCUS


def test_tapping_focus_again_keeps_the_focus_that_runs(use_cases, store, clock):
    start(use_cases)
    first = focus(use_cases)
    clock.advance(minutes=3)
    assert focus(use_cases) == first
    assert len(store.timers) == 1


def test_starting_a_task_with_focus_starts_the_first_focus(use_cases, store):
    start(use_cases, focus=True)
    [started] = store.timers.values()
    assert (started.phase, started.round, started.task_id, started.started_at) == (
        Phase.FOCUS, 1, running_task_id(store), START
    )


def test_a_switch_stops_the_old_tasks_timer_and_can_start_a_focus_on_the_new_one(use_cases, store, clock):
    start(use_cases, "First", focus=True)
    first_task = running_task_id(store)
    clock.advance(minutes=10)
    start(use_cases, "Second", focus=True, ending_task_id=first_task)
    old, new = sorted(store.timers.values(), key=lambda t: t.timer_id)
    assert old.closed_at == clock.now() and not ran_full_length(ends_at=old.ends_at, closed_at=old.closed_at)
    assert new.live and new.task_id == running_task_id(store) != first_task and new.round == 1


def test_ending_the_task_stops_its_timer(use_cases, store, clock):
    start(use_cases, focus=True)
    clock.advance(minutes=7)
    run(use_cases.end_task, EndTaskRequest(MEMBER_ID, CHANNEL_ID))
    [stopped] = store.timers.values()
    assert stopped.closed_at == clock.now()


def test_ending_the_task_after_the_focus_ran_out_counts_it(use_cases, store, clock):
    start(use_cases, focus=True)
    task_id = running_task_id(store)
    clock.advance(minutes=26)  # before the ticker noticed
    end_id = run(use_cases.end_task, EndTaskRequest(MEMBER_ID, CHANNEL_ID))
    [done] = store.timers.values()
    assert done.closed_at == done.ends_at
    assert run(use_cases.get_entry_receipt, GetEntryReceiptRequest(MEMBER_ID, end_id)).task.focuses == 1
    assert Bonus.FOCUS in store.entries[end_id].bonuses
    assert asyncio.run(store.completed_focuses(task_id)) == 1


def test_a_break_stops_a_focus(use_cases, store, clock):
    start(use_cases, focus=True)
    clock.advance(minutes=5)
    log(use_cases, EntryKind.BREAK, text=None)
    [stopped] = store.timers.values()
    assert stopped.closed_at == clock.now()


def test_a_moment_or_a_drift_leaves_the_focus_running(use_cases, store, clock):
    start(use_cases, focus=True)
    clock.advance(minutes=5)
    log(use_cases)
    log(use_cases, EntryKind.DRIFT, text=None)
    [still] = store.timers.values()
    assert still.live


def test_stopping_closes_whatever_runs_and_is_harmless_with_nothing(use_cases, store, clock):
    run(use_cases.stop_timer, StopTimerRequest(MEMBER_ID))
    start(use_cases, focus=True)
    clock.advance(minutes=4)
    run(use_cases.stop_timer, StopTimerRequest(MEMBER_ID))
    [stopped] = store.timers.values()
    assert stopped.closed_at == clock.now()
    assert status(use_cases).timer.closed_at == clock.now()


# --- The ticker -----------------------------------------------------------------------------


def test_a_focus_that_ran_out_starts_its_break_from_the_moment_it_ended(use_cases, store, clock):
    start(use_cases, focus=True)
    [focus_id] = store.timers
    assert finish(use_cases, focus_id) is None  # not yet
    clock.advance(minutes=25, seconds=20)
    [due] = run(use_cases.list_due_timers, ListDueTimersRequest())
    assert (due.timer_id, due.phase, due.round, due.channel_id, due.late) == (focus_id, Phase.FOCUS, 1, CHANNEL_ID, False)
    break_id = finish(use_cases, focus_id)
    rest = timer(store, break_id)
    assert timer(store, focus_id).closed_at == START + FOCUS
    assert (rest.phase, rest.round, rest.started_at, rest.ends_at) == (Phase.SHORT_BREAK, 1, START + FOCUS, START + FOCUS + SHORT)
    assert finish(use_cases, focus_id) is None  # once
    assert run(use_cases.list_due_timers, ListDueTimersRequest()) == []


def test_the_fourth_focus_earns_the_long_break_and_the_round_starts_again(use_cases, store, clock):
    turn_on(use_cases, 15, 3, 20)
    start(use_cases)
    rounds = []
    for _ in range(FOCUSES_PER_ROUND + 1):
        focus_id = focus(use_cases)
        rounds.append(timer(store, focus_id).round)
        clock.advance(minutes=15)
        rest = timer(store, finish(use_cases, focus_id))
        clock.advance(minutes=1)
    assert rounds == [1, 2, 3, 4, 1]
    assert rest.phase is Phase.SHORT_BREAK
    long_breaks = [t for t in store.timers.values() if t.phase is Phase.LONG_BREAK]
    assert len(long_breaks) == 1 and long_breaks[0].ends_at - long_breaks[0].started_at == timedelta(minutes=20)


def test_skipping_a_break_starts_the_next_focus_now(use_cases, store, clock):
    start(use_cases, focus=True)
    [focus_id] = store.timers
    clock.advance(minutes=25)
    break_id = finish(use_cases, focus_id)
    clock.advance(minutes=1)
    next_id = focus(use_cases)
    assert timer(store, break_id).closed_at == clock.now()
    assert (timer(store, next_id).phase, timer(store, next_id).round) == (Phase.FOCUS, 2)


def test_a_break_that_ran_out_is_followed_by_nothing(use_cases, store, clock):
    start(use_cases, focus=True)
    [focus_id] = store.timers
    clock.advance(minutes=25)
    break_id = finish(use_cases, focus_id)
    clock.advance(minutes=5)
    assert finish(use_cases, break_id) is None
    assert all(not t.live for t in store.timers.values())
    assert status(use_cases).next_round == 2


def test_a_timer_noticed_late_closes_quietly_with_no_break(use_cases, store, clock):
    start(use_cases, focus=True)
    [focus_id] = store.timers
    clock.advance(hours=3)
    [due] = run(use_cases.list_due_timers, ListDueTimersRequest())
    assert due.late
    assert finish(use_cases, focus_id) is None
    assert timer(store, focus_id).closed_at == START + FOCUS  # it still ran its full length
    assert len(store.timers) == 1


def test_a_stopped_timer_is_not_finished(use_cases, store, clock):
    start(use_cases, focus=True)
    [focus_id] = store.timers
    clock.advance(minutes=10)
    run(use_cases.stop_timer, StopTimerRequest(MEMBER_ID))
    clock.advance(minutes=20)
    assert run(use_cases.list_due_timers, ListDueTimersRequest()) == []
    assert finish(use_cases, focus_id) is None


def test_a_ring_goes_only_where_the_member_still_sees_the_channel(use_cases, store, clock, platform):
    start(use_cases, focus=True)
    platform.hidden_from[CHANNEL_ID] = {MEMBER_ID}
    clock.advance(minutes=26)
    [due] = run(use_cases.list_due_timers, ListDueTimersRequest())
    assert due.channel_id is None


def test_due_timers_come_first_to_run_out_first(use_cases, store, clock):
    start(use_cases, focus=True)
    clock.advance(minutes=1)
    start(use_cases, "Other's", focus=True, user_id=OTHER_MEMBER_ID)
    clock.advance(minutes=30)
    assert [due.user_id for due in run(use_cases.list_due_timers, ListDueTimersRequest())] == [MEMBER_ID, OTHER_MEMBER_ID]


# --- In the journal -------------------------------------------------------------------------


def test_the_card_shows_the_timer_that_runs_then_the_last_one_of_the_task(use_cases, store, clock):
    assert status(use_cases).task is None and status(use_cases).timer is None
    start(use_cases)
    assert (status(use_cases).timer, status(use_cases).next_round) == (None, 1)
    focus_id = focus(use_cases)
    clock.advance(minutes=10)
    shown = status(use_cases)
    assert (shown.timer.timer_id, shown.timer.live, shown.now) == (focus_id, True, clock.now())
    run(use_cases.end_task, EndTaskRequest(MEMBER_ID, CHANNEL_ID))
    start(use_cases, "Next")
    assert status(use_cases).timer is None  # the last timer was another task's


def test_the_log_form_asks_what_a_focus_got_done_once(use_cases, store, clock):
    start(use_cases, focus=True)
    prompt = run(use_cases.get_log_prompt, GetLogPromptRequest(MEMBER_ID))
    assert prompt.timer is not None and prompt.focus_done is None
    clock.advance(minutes=25)  # its time is up, even before the ticker closes it
    assert run(use_cases.get_log_prompt, GetLogPromptRequest(MEMBER_ID)).focus_done.round == 1
    [focus_id] = store.timers
    finish(use_cases, focus_id)
    clock.advance(minutes=1)
    assert run(use_cases.get_log_prompt, GetLogPromptRequest(MEMBER_ID)).focus_done.round == 1
    note = log(use_cases)
    assert store.entries[note].xp == BASE_XP[EntryKind.NOTE] + BONUS_XP[Bonus.FOCUS]
    assert run(use_cases.get_log_prompt, GetLogPromptRequest(MEMBER_ID)).focus_done is None
    clock.advance(minutes=1)
    assert Bonus.FOCUS not in store.entries[log(use_cases, text="More")].bonuses


def test_a_moment_during_a_focus_earns_no_focus_bonus(use_cases, store, clock):
    start(use_cases, focus=True)
    clock.advance(minutes=10)
    assert Bonus.FOCUS not in store.entries[log(use_cases)].bonuses


def test_a_stopped_focus_earns_no_bonus(use_cases, store, clock):
    start(use_cases, focus=True)
    clock.advance(minutes=10)
    run(use_cases.stop_timer, StopTimerRequest(MEMBER_ID))
    clock.advance(minutes=30)
    assert Bonus.FOCUS not in store.entries[log(use_cases)].bonuses


def test_the_receipt_carries_the_running_timer_and_the_setting(use_cases, store, clock):
    turn_on(use_cases)
    start_id = start(use_cases, focus=True)
    receipt = run(use_cases.get_entry_receipt, GetEntryReceiptRequest(MEMBER_ID, start_id))
    assert receipt.timer.phase is Phase.FOCUS and receipt.pomodoro.enabled
    run(use_cases.stop_timer, StopTimerRequest(MEMBER_ID))
    assert run(use_cases.get_entry_receipt, GetEntryReceiptRequest(MEMBER_ID, start_id)).timer is None


def test_completed_focuses_count_on_the_task_in_progress_and_in_the_export(use_cases, store, clock):
    start(use_cases)
    for _ in range(2):
        focus_id = focus(use_cases)
        clock.advance(minutes=25)
        finish(use_cases, focus_id)
        clock.advance(minutes=6)
    focus(use_cases)
    clock.advance(minutes=3)
    run(use_cases.stop_timer, StopTimerRequest(MEMBER_ID))  # not counted
    task_id = running_task_id(store)
    assert status(use_cases).task.focuses == 2
    assert run(use_cases.get_progress, GetProgressRequest(MEMBER_ID)).focuses == 2
    assert run(use_cases.export_journal, ExportJournalRequest(MEMBER_ID)).focuses == {task_id: 2}


def test_no_nudge_while_a_timer_runs(use_cases, store, clock):
    run(use_cases.set_nudges, SetNudgesRequest(MEMBER_ID, CHANNEL_ID, 15, 0, 0))
    start(use_cases, focus=True)
    clock.advance(minutes=20)
    assert run(use_cases.list_due_nudges, ListDueNudgesRequest()) == []
    run(use_cases.stop_timer, StopTimerRequest(MEMBER_ID))
    assert [due.user_id for due in run(use_cases.list_due_nudges, ListDueNudgesRequest())] == [MEMBER_ID]


def test_undoing_a_tasks_start_deletes_its_timers(use_cases, store):
    start_id = start(use_cases, focus=True)
    run(use_cases.delete_entry, DeleteEntryRequest(MEMBER_ID, start_id))
    assert store.timers == {}


def test_erasing_the_journal_takes_the_timers_and_the_settings(use_cases, store):
    turn_on(use_cases)
    start(use_cases, focus=True)
    start(use_cases, "Theirs", focus=True, user_id=OTHER_MEMBER_ID)
    run(use_cases.erase_journal, EraseJournalRequest(MEMBER_ID))
    assert MEMBER_ID not in store.pomodoros
    assert [t.user_id for t in store.timers.values()] == [OTHER_MEMBER_ID]
