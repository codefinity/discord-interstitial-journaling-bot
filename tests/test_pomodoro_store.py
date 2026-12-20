"""The pomodoro timer on the real database: the write side's repository, the read side's SQL, and the schema.

The last test runs the whole timer end to end through main.build_use_cases,
as the bot runs it: commands on SQLAlchemy, queries on plain SQL.
"""

import sqlite3
from contextlib import closing
from datetime import timedelta

import pytest

from bot.core.domain.entry import EntryKind
from bot.core.domain.nudges import NudgeSettings
from bot.core.domain.pomodoro import POMODORO_DEFAULTS, NewTimer, Phase, PomodoroSettings
from bot.core.domain.rewards import Bonus
from bot.core.ports.driving.commands.journaling import LogEntryRequest
from bot.core.ports.driving.commands.pomodoro import FinishTimerRequest, SetPomodoroRequest
from bot.core.ports.driving.commands.tasks import EndTaskRequest, StartTaskRequest
from bot.core.ports.driving.queries.journaling import GetLogPromptRequest
from bot.core.ports.driving.queries.pomodoro import GetTimerRequest, ListDueTimersRequest
from bot.core.ports.driving.queries.review import GetProgressRequest
from main import build_use_cases
from tests.database import CHANNEL_ID, GUILD_ID, MEMBER_ID, MORNING, OTHER_MEMBER_ID, rows, with_adapters
from tests.fakes import JOURNAL_CHANNEL_IDS, FakeChatPlatform, FakeClock
from tests.fakes import CHANNEL_ID as FAKE_CHANNEL_ID
from tests.fakes import MEMBER_ID as FAKE_MEMBER_ID
from tests.fakes import START as FAKE_START

FOCUS = timedelta(minutes=25)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "journal.db"


def a_timer(task_id, *, user_id=MEMBER_ID, phase=Phase.FOCUS, round=1, at=MORNING, minutes=25):
    return NewTimer(
        user_id=user_id,
        task_id=task_id,
        guild_id=GUILD_ID,
        channel_id=CHANNEL_ID,
        phase=phase,
        round=round,
        started_at=at,
        ends_at=at + timedelta(minutes=minutes),
    )


def test_settings_default_to_off_and_keep_what_was_saved(path):
    async def steps(a):
        before = await a.pomodoros.get_pomodoro(MEMBER_ID), await a.reader.pomodoro_settings(MEMBER_ID)
        await a.pomodoros.save_pomodoro(MEMBER_ID, PomodoroSettings(True, 50, 10, 30))
        await a.pomodoros.save_pomodoro(MEMBER_ID, PomodoroSettings(False, 45, 10, 30))
        after = await a.pomodoros.get_pomodoro(MEMBER_ID), await a.reader.pomodoro_settings(MEMBER_ID)
        return before, after

    before, after = with_adapters(path, steps)
    assert before == (POMODORO_DEFAULTS, POMODORO_DEFAULTS)
    assert after == (PomodoroSettings(False, 45, 10, 30),) * 2
    assert rows(path, "SELECT user_id FROM profiles") == [(MEMBER_ID,)]  # saving created the profile


def test_one_timer_runs_at_a_time_and_closes_once(path):
    async def steps(a):
        task_id = await a.running_task_id()
        first = await a.pomodoros.start_timer(a_timer(task_id))
        second = await a.pomodoros.start_timer(a_timer(task_id, at=MORNING + timedelta(minutes=1)))
        live = await a.pomodoros.live_timer(MEMBER_ID)
        closed = await a.pomodoros.close_timer(first, at=MORNING + timedelta(minutes=9))
        again = await a.pomodoros.close_timer(first, at=MORNING + timedelta(minutes=10))
        next_one = await a.pomodoros.start_timer(a_timer(task_id, at=MORNING + timedelta(minutes=10)))
        return first, second, live, closed, again, next_one, await a.pomodoros.live_timer(MEMBER_ID)

    first, second, live, closed, again, next_one, now_live = with_adapters(path, steps)
    assert second is None
    assert (live.timer_id, live.phase, live.round, live.started_at, live.ends_at, live.closed_at) == (
        first, Phase.FOCUS, 1, MORNING, MORNING + FOCUS, None
    )
    assert (live.user_id, live.guild_id, live.channel_id) == (MEMBER_ID, GUILD_ID, CHANNEL_ID)
    assert (closed, again) == (True, False)
    assert now_live.timer_id == next_one != first


def test_only_focuses_closed_at_their_end_count(path):
    async def steps(a):
        task_id = await a.running_task_id()
        done = await a.pomodoros.start_timer(a_timer(task_id))
        await a.pomodoros.close_timer(done, at=MORNING + FOCUS)
        later = MORNING + timedelta(minutes=30)
        rest = await a.pomodoros.start_timer(a_timer(task_id, phase=Phase.SHORT_BREAK, at=MORNING + FOCUS, minutes=5))
        await a.pomodoros.close_timer(rest, at=MORNING + FOCUS + timedelta(minutes=5))
        stopped = await a.pomodoros.start_timer(a_timer(task_id, round=2, at=later))
        await a.pomodoros.close_timer(stopped, at=later + timedelta(minutes=3))
        live = await a.pomodoros.start_timer(a_timer(task_id, round=2, at=later + timedelta(minutes=4)))
        reader = a.reader
        return (
            await a.pomodoros.completed_focuses(task_id),
            await a.pomodoros.last_focus_completed_at(MEMBER_ID),
            await a.pomodoros.last_focus_completed_at(OTHER_MEMBER_ID),
            (await reader.running_task(MEMBER_ID)).focuses,
            (await reader.totals(MEMBER_ID, today=MORNING.date())).focuses,
            await reader.focus_counts(MEMBER_ID),
            await reader.latest_timer(MEMBER_ID),
            await reader.latest_timer(MEMBER_ID, phase=Phase.SHORT_BREAK),
            await reader.live_timers(),
            task_id,
            live,
            rest,
        )

    completed, last, nobody, task_focuses, total, counts, latest, latest_break, live_timers, task_id, live, rest = (
        with_adapters(path, steps)
    )
    assert (completed, last, nobody, task_focuses, total, counts) == (1, MORNING + FOCUS, None, 1, 1, {task_id: 1})
    assert latest.timer_id == live and latest.live and not latest.completed
    assert latest_break.timer_id == rest and latest_break.completed and latest_break.length == timedelta(minutes=5)
    assert [(record.user_id, record.timer.timer_id) for record in live_timers] == [(MEMBER_ID, live)]


def test_live_timers_come_first_to_run_out_first(path):
    async def steps(a):
        mine = await a.pomodoros.start_timer(a_timer(await a.running_task_id(), minutes=50))
        theirs = await a.pomodoros.start_timer(
            a_timer(await a.running_task_id(OTHER_MEMBER_ID), user_id=OTHER_MEMBER_ID, minutes=15)
        )
        return [record.timer.timer_id for record in await a.reader.live_timers()], theirs, mine

    order, theirs, mine = with_adapters(path, steps)
    assert order == [theirs, mine]


def test_a_nudge_candidate_says_whether_a_timer_runs(path):
    async def steps(a):
        await a.profiles.save_nudges(MEMBER_ID, NudgeSettings(30), channel_id=CHANNEL_ID, now=MORNING)
        before = [c.timer_running for c in await a.reader.nudge_candidates()]
        await a.pomodoros.start_timer(a_timer(await a.running_task_id()))
        return before, [c.timer_running for c in await a.reader.nudge_candidates()]

    assert with_adapters(path, steps) == ([False], [True])


def test_deleting_a_task_deletes_its_timers(path):
    async def steps(a):
        task_id = await a.running_task_id()
        await a.pomodoros.start_timer(a_timer(task_id))
        return await a.tasks.delete_task(task_id)

    assert with_adapters(path, steps) is True
    assert rows(path, "SELECT id FROM timers") == []


def test_erasing_takes_the_members_timers_and_settings_and_nothing_else(path):
    async def steps(a):
        for user_id in (MEMBER_ID, OTHER_MEMBER_ID):
            await a.pomodoros.save_pomodoro(user_id, PomodoroSettings(enabled=True))
            await a.pomodoros.start_timer(a_timer(await a.running_task_id(user_id), user_id=user_id))
        await a.profiles.erase(MEMBER_ID)

    with_adapters(path, steps)
    assert rows(path, "SELECT user_id FROM timers") == [(OTHER_MEMBER_ID,)]
    assert rows(path, "SELECT user_id FROM pomodoro_settings") == [(OTHER_MEMBER_ID,)]


def test_a_database_from_before_the_timer_gets_its_tables(path):
    with_adapters(path, lambda a: a.profiles.get_or_create(MEMBER_ID))
    rows(path, "DROP TABLE timers")
    rows(path, "DROP TABLE pomodoro_settings")
    with_adapters(path, lambda a: a.pomodoros.get_pomodoro(MEMBER_ID))
    tables = {name for (name,) in rows(path, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"timers", "pomodoro_settings"} <= tables
    assert rows(path, "SELECT user_id FROM profiles") == [(MEMBER_ID,)]


TIMER_COLUMNS = "user_id, task_id, guild_id, channel_id, phase, round, started_at, ends_at"


@pytest.mark.parametrize(
    "sql",
    [
        f"INSERT INTO timers ({TIMER_COLUMNS}) VALUES (1, 1, 1, 1, 'nap', 1, '2026-12-19 09:00:00', '2026-12-19 09:25:00')",
        f"INSERT INTO timers ({TIMER_COLUMNS}) VALUES (1, 1, 1, 1, 'focus', 5, '2026-12-19 09:00:00', '2026-12-19 09:25:00')",
        f"INSERT INTO timers ({TIMER_COLUMNS}) VALUES (1, 1, 1, 1, 'focus', 1, '2026-12-19 09:00:00', '2026-12-19 09:00:00')",
        f"INSERT INTO timers ({TIMER_COLUMNS}, closed_at) VALUES (1, 1, 1, 1, 'focus', 1, '2026-12-19 09:00:00',"
        " '2026-12-19 09:25:00', '2026-12-19 09:26:00')",
        f"INSERT INTO timers ({TIMER_COLUMNS}) VALUES (1, 999, 1, 1, 'focus', 1, '2026-12-19 09:00:00', '2026-12-19 09:25:00')",
        "INSERT INTO pomodoro_settings (user_id, enabled, focus_minutes, short_break_minutes, long_break_minutes)"
        " VALUES (1, 1, 0, 5, 15)",
    ],
)
def test_the_database_refuses_timers_the_domain_forbids(path, sql):
    async def steps(a):
        await a.running_task_id(1)

    with_adapters(path, steps)
    with pytest.raises(sqlite3.IntegrityError):
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute(sql)


def test_a_pomodoro_morning_end_to_end(tmp_path):
    clock = FakeClock()

    async def steps(a):
        use_cases = build_use_cases(
            platform=FakeChatPlatform(),
            entries=a.entries,
            profiles=a.profiles,
            achievements=a.achievements,
            tasks=a.tasks,
            pomodoros=a.pomodoros,
            reader=a.reader,
            clock=clock,
            journal_channel_ids=JOURNAL_CHANNEL_IDS,
        )
        member = FAKE_MEMBER_ID
        await use_cases.set_pomodoro.execute(SetPomodoroRequest(member, True, 15, 3, 10))
        await use_cases.start_task.execute(StartTaskRequest(member, FAKE_CHANNEL_ID, "Slides", focus=True))
        card = await use_cases.get_timer.execute(GetTimerRequest(member))
        clock.advance(minutes=15, seconds=10)
        [due] = await use_cases.list_due_timers.execute(ListDueTimersRequest())
        break_id = await use_cases.finish_timer.execute(FinishTimerRequest(member, due.timer_id))
        on_break = await use_cases.get_timer.execute(GetTimerRequest(member))
        prompt = await use_cases.get_log_prompt.execute(GetLogPromptRequest(member))
        note = await use_cases.log_entry.execute(LogEntryRequest(member, FAKE_CHANNEL_ID, EntryKind.NOTE, text="Intro done"))
        clock.advance(minutes=3)
        [break_due] = await use_cases.list_due_timers.execute(ListDueTimersRequest())
        after_break = await use_cases.finish_timer.execute(FinishTimerRequest(member, break_due.timer_id))
        await use_cases.end_task.execute(EndTaskRequest(member, FAKE_CHANNEL_ID))
        progress = await use_cases.get_progress.execute(GetProgressRequest(member))
        [note_view] = [e for e in await a.reader.all_entries(member) if e.entry_id == note]
        return card, due, break_id, on_break, prompt, note_view, break_due, after_break, progress

    card, due, break_id, on_break, prompt, note, break_due, after_break, progress = with_adapters(
        tmp_path / "journal.db", steps
    )
    assert (card.timer.phase, card.timer.round, card.timer.ends_at) == (Phase.FOCUS, 1, FAKE_START + timedelta(minutes=15))
    assert (due.phase, due.late, due.channel_id) == (Phase.FOCUS, False, FAKE_CHANNEL_ID)
    assert on_break.timer.timer_id == break_id and on_break.timer.phase is Phase.SHORT_BREAK
    assert on_break.task.focuses == 1 and on_break.next_round == 2
    assert prompt.focus_done.round == 1 and prompt.timer.timer_id == break_id
    assert Bonus.FOCUS in note.bonuses
    assert (break_due.timer_id, after_break) == (break_id, None)
    assert progress.focuses == 1
