"""The pomodoro timer through the Discord UI: the choice, the visual card, /focus, and the ticker's rings."""

import asyncio
from datetime import timedelta

import discord
import pytest

from bot.adapters.driving.discord.ui import theme
from bot.adapters.driving.discord.ui.home import session_embed
from bot.adapters.driving.discord.ui.journal import LogModal, StartTaskModal
from bot.adapters.driving.discord.ui.pomodoro import (
    CARD_EDIT_SECONDS,
    RING_LIFETIME,
    RingButton,
    Ticker,
    TimerAction,
    TimerButton,
    TimerCards,
    focus_command,
    timer_embed,
)
from bot.adapters.driving.discord.ui.messages import Show
from bot.adapters.driving.discord.ui.settings import Action, PomodoroModal, SettingsButton
from bot.core.domain.pomodoro import Phase, PomodoroSettings
from bot.core.ports.driving.commands.pomodoro import StartFocusRequest
from bot.core.ports.driving.commands.tasks import StartTaskRequest
from bot.core.ports.driving.queries.journaling import GetLogPromptRequest
from bot.core.ports.driving.queries.pomodoro import GetTimerRequest
from bot.core.ports.driving.queries.settings import GetSettingsRequest
from tests.discord_fakes import (
    FakeMessage,
    FakeSentMessage,
    FakeTextChannel,
    click,
    connect,
    custom_ids,
    interact,
    picked,
    submit,
    typed,
)
from tests.fakes import CHANNEL_ID, MEMBER_ID, OTHER_MEMBER_ID, START


@pytest.fixture
def channel():
    return FakeTextChannel(CHANNEL_ID)


@pytest.fixture
def client(platform, store, clock, channel):
    return connect(platform, store, clock, channel)


def run(use_case, request):
    return asyncio.run(use_case.execute(request))


def turn_on(store, **lengths):
    store.pomodoros[MEMBER_ID] = PomodoroSettings(enabled=True, **lengths)


def start_task(client, *, focus=False, title="Write the report"):
    run(client.use_cases.start_task, StartTaskRequest(MEMBER_ID, CHANNEL_ID, title, focus=focus))


def prompt(client, user_id=MEMBER_ID):
    return run(client.use_cases.get_log_prompt, GetLogPromptRequest(user_id))


def live_timers(store):
    return [timer for timer in store.timers.values() if timer.live]


def card_of(interaction):
    [(_, sent)] = interaction.followup.sent
    assert sent["ephemeral"] is True
    return sent["embed"], sent["view"]


def tick(client):
    asyncio.run(Ticker(client).tick())


# --- The choice -----------------------------------------------------------------------------


def test_the_settings_card_offers_the_timer_and_its_form_turns_it_on(client, store):
    shown = click(client, lambda: SettingsButton(Action.OPEN, Show.NEW))
    [(_, sent)] = shown.followup.sent
    field = next(f for f in sent["embed"].fields if "Pomodoro" in f.name)
    assert field.value.startswith("**Off.**")
    assert "journal:settings:pomodoro:edit" in custom_ids(sent["view"])

    opened = click(client, lambda: SettingsButton(Action.POMODORO))
    form = opened.response.modal
    assert isinstance(form, PomodoroModal)

    def fill(modal):
        picked(modal.enabled, "on")
        picked(modal.focus, "50")
        picked(modal.short_break, "10")
        picked(modal.long_break, "30")

    settings = run(client.use_cases.get_settings, GetSettingsRequest(MEMBER_ID))
    saved = submit(client, lambda: PomodoroModal(Show.EDIT, settings), fill)
    assert store.pomodoros[MEMBER_ID] == PomodoroSettings(True, 50, 10, 30)
    [redrawn] = saved.edits
    field = next(f for f in redrawn["embed"].fields if "Pomodoro" in f.name)
    assert field.value.startswith("**On:** 50-min focuses, 10-min breaks")


def test_a_form_left_as_it_was_keeps_the_settings(client, store):
    turn_on(store, focus_minutes=45)
    settings = run(client.use_cases.get_settings, GetSettingsRequest(MEMBER_ID))
    submit(client, lambda: PomodoroModal(Show.EDIT, settings), lambda modal: None)
    assert store.pomodoros[MEMBER_ID] == PomodoroSettings(True, 45)


def test_the_start_form_offers_the_timer_ticked_only_when_it_is_on(client, store):
    async def build(p):
        return StartTaskModal(CHANNEL_ID, p)

    assert asyncio.run(build(prompt(client))).focus_input is None
    turn_on(store, focus_minutes=20, short_break_minutes=3)
    form = asyncio.run(build(prompt(client)))
    assert form.focus_input is not None and form.focus_input.default is True
    label = form.children[-1]
    assert "pomodoro" in label.text and "20 min of focus, then a 3-min break" in label.description


def test_a_ticked_start_starts_the_focus_and_the_receipt_shows_it(client, store):
    turn_on(store)

    def fill(modal):
        typed(modal.task_input, "Write the report")
        modal.focus_input._value = True

    asked = prompt(client)
    done = submit(client, lambda: StartTaskModal(CHANNEL_ID, asked), fill)
    [timer] = live_timers(store)
    assert timer.phase is Phase.FOCUS
    [(_, sent)] = done.followup.sent
    assert "**Focus 1 of 4**" in sent["embed"].description
    assert "journal:timer:show:new" in custom_ids(sent["view"])


def test_an_unticked_start_starts_no_timer_and_offers_focus(client, store):
    turn_on(store)

    def fill(modal):
        typed(modal.task_input, "Write the report")
        modal.focus_input._value = False

    asked = prompt(client)
    done = submit(client, lambda: StartTaskModal(CHANNEL_ID, asked), fill)
    assert store.timers == {}
    [(_, sent)] = done.followup.sent
    assert "journal:timer:focus:new" in custom_ids(sent["view"])
    assert "Focus 1 of 4" not in sent["embed"].description


def test_with_the_timer_off_receipts_offer_no_timer(client, store):
    def fill(modal):
        typed(modal.task_input, "Write the report")

    asked = prompt(client)
    done = submit(client, lambda: StartTaskModal(CHANNEL_ID, asked), fill)
    [(_, sent)] = done.followup.sent
    assert not any(custom_id.startswith("journal:timer") for custom_id in custom_ids(sent["view"]))


# --- /focus and the card --------------------------------------------------------------------


def test_focus_with_no_task_asks_for_one_with_the_timer_ticked(client, store):
    asked = interact(client, focus_command.callback)
    form = asked.response.modal
    assert isinstance(form, StartTaskModal) and form.focus_input is not None
    assert form.title.endswith("First, what's your task?")


def test_focus_during_a_task_starts_a_focus_and_shows_the_card(client, store):
    start_task(client)
    shown = interact(client, focus_command.callback)
    embed, view = card_of(shown)
    [timer] = live_timers(store)
    assert embed.title == f"{theme.TOMATO_EMOJI} Focus 1 of 4"
    assert "**Write the report**" in embed.description and "25 min" in embed.description
    assert theme.ts(timer.ends_at, "R") in embed.description
    assert theme.tomatoes(0, growing=True) in embed.description
    assert custom_ids(view)[:2] == ["journal:timer:show:edit", "journal:timer:stop:edit"]
    assert {"journal:log:note", "journal:log:drift", "journal:log:end"} <= set(custom_ids(view))
    assert client.timer_cards.watched == {MEMBER_ID}


def test_focus_again_shows_the_same_timer(client, store, clock):
    start_task(client, focus=True)
    clock.advance(minutes=10)
    shown = interact(client, focus_command.callback)
    embed, _ = card_of(shown)
    assert len(store.timers) == 1
    assert "10 of 25 min" in embed.description and "15 min" in embed.description


def test_stop_redraws_the_card_without_shame(client, store, clock):
    start_task(client, focus=True)
    clock.advance(minutes=12)
    stopped = click(client, lambda: TimerButton(TimerAction.STOP, Show.EDIT))
    assert live_timers(store) == []
    [redrawn] = stopped.edits
    assert redrawn["embed"].title == f"{theme.TOMATO_EMOJI} Focus stopped"
    assert "every minute of focus counts" in redrawn["embed"].description
    assert "journal:timer:focus:edit" in custom_ids(redrawn["view"])
    assert client.timer_cards.watched == set()


def test_the_cards_focus_button_starts_one(client, store):
    start_task(client)
    started = click(client, lambda: TimerButton(TimerAction.FOCUS, Show.EDIT))
    assert len(live_timers(store)) == 1
    [redrawn] = started.edits
    assert redrawn["embed"].title.endswith("Focus 1 of 4")


def test_the_card_with_no_task_offers_to_start_one(client, store):
    shown = click(client, lambda: TimerButton(TimerAction.SHOW, Show.NEW))
    embed, view = card_of(shown)
    assert embed.title.endswith("Pomodoro timer")
    assert custom_ids(view) == ["journal:log:start"]


def test_a_focus_without_a_task_is_refused_with_a_way_out(client, store):
    refused = click(client, lambda: TimerButton(TimerAction.FOCUS, Show.NEW))
    [(text, sent)] = refused.followup.sent
    assert "No task is running" in text and custom_ids(sent["view"]) == ["journal:log:start"]


def test_the_card_tells_the_break_and_offers_to_skip_it(client, store, clock):
    start_task(client, focus=True)
    clock.advance(minutes=25)
    tick(client)
    shown = click(client, lambda: TimerButton(TimerAction.SHOW, Show.NEW))
    embed, view = card_of(shown)
    assert embed.title == "\N{HOT BEVERAGE} Short break"
    assert theme.tomatoes(1) in embed.description
    assert embed.colour == theme.TIMER_COLOUR[Phase.SHORT_BREAK]
    assert "journal:timer:focus:edit" in custom_ids(view)
    assert "journal:log:drift" not in custom_ids(view)


# --- The ticker -----------------------------------------------------------------------------


def test_a_focus_that_ran_out_rings_the_member_without_naming_the_task(client, store, clock, channel):
    start_task(client, focus=True, title="Secret plans")
    clock.advance(minutes=25, seconds=30)
    tick(client)
    [ring] = channel.sent
    assert ring.content.startswith(f"<@{MEMBER_ID}> {theme.TOMATO_EMOJI} **Focus 1 done!**")
    assert "a break, until" in ring.content and "Secret plans" not in ring.content
    assert ring.allowed_mentions.users[0].id == MEMBER_ID and ring.delete_after == RING_LIFETIME
    assert custom_ids(ring.view) == [f"journal:pomodoro:{MEMBER_ID}:log", f"journal:pomodoro:{MEMBER_ID}:end"]
    assert client.channel_cards.arrived == [CHANNEL_ID]
    [rest] = live_timers(store)
    assert rest.phase is Phase.SHORT_BREAK


def test_a_break_that_ran_out_offers_the_next_focus(client, store, clock, channel):
    start_task(client, focus=True)
    clock.advance(minutes=25)
    tick(client)
    clock.advance(minutes=5)
    tick(client)
    ring = channel.sent[-1]
    assert "**Break's over!** Ready for focus 2?" in ring.content
    assert custom_ids(ring.view)[0] == f"journal:pomodoro:{MEMBER_ID}:focus"
    assert live_timers(store) == []


def test_a_timer_found_late_is_closed_without_a_ring(client, store, clock, channel):
    start_task(client, focus=True)
    clock.advance(hours=2)
    tick(client)
    assert channel.sent == [] and live_timers(store) == []


def test_a_ring_that_cannot_be_posted_still_closes_the_timer(client, store, clock, channel):
    start_task(client, focus=True)
    channel.fail_with = discord.HTTPException(type("Response", (), {"status": 403, "reason": "Forbidden"})(), "no")
    clock.advance(minutes=26)
    tick(client)
    assert [t.phase for t in live_timers(store)] == [Phase.SHORT_BREAK]


def test_the_ticker_redraws_the_card_a_member_watches(client, store, clock):
    start_task(client, focus=True)
    shown = interact(client, focus_command.callback)
    [card] = shown.followup.messages
    tick(client)  # nothing changed yet
    assert card.edits == []
    clock.advance(minutes=5)
    tick(client)
    assert "5 of 25 min" in card.edits[-1]["embed"].description
    clock.advance(minutes=20)
    tick(client)
    assert card.edits[-1]["embed"].title == "\N{HOT BEVERAGE} Short break"


def test_only_the_member_may_answer_their_ring(client, store, clock):
    start_task(client, focus=True)
    other = click(client, lambda: RingButton(MEMBER_ID, "log"), user_id=OTHER_MEMBER_ID)
    assert "someone else's" in other.replies()[0]
    assert other.response.modal is None


def test_logging_from_a_ring_asks_what_the_focus_got_done(client, store, clock):
    start_task(client, focus=True)
    clock.advance(minutes=25)
    tick(client)
    message = FakeMessage()
    opened = click(client, lambda: RingButton(MEMBER_ID, "log"), message=message)
    form = opened.response.modal
    assert isinstance(form, LogModal)
    assert form.title == f"{theme.TOMATO_EMOJI} Focus 1 done!"
    assert form.done is message


def test_starting_the_next_focus_from_a_ring_shows_the_card_and_clears_the_ring(client, store, clock):
    start_task(client, focus=True)
    clock.advance(minutes=25)
    tick(client)
    clock.advance(minutes=5)
    tick(client)
    message = FakeMessage()
    started = click(client, lambda: RingButton(MEMBER_ID, "focus"), message=message)
    embed, _ = card_of(started)
    assert embed.title.endswith("Focus 2 of 4")
    assert message.deleted


# --- Redrawing the cards --------------------------------------------------------------------


class Moment:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def status_of(client):
    return run(client.use_cases.get_timer, GetTimerRequest(MEMBER_ID))


def test_a_card_is_redrawn_only_while_discord_lets_the_bot_edit_it(client, store, clock):
    start_task(client, focus=True)
    moment = Moment()
    cards = TimerCards(now=moment)
    card = FakeSentMessage()
    cards.watch(MEMBER_ID, card.edit, timer_embed(status_of(client)))
    moment.now = CARD_EDIT_SECONDS + 1
    clock.advance(minutes=5)

    async def get(user_id):
        return await client.use_cases.get_timer.execute(GetTimerRequest(user_id))

    asyncio.run(cards.redraw(get))
    assert card.edits == [] and cards.watched == set()


def test_a_dismissed_card_is_forgotten(client, store, clock):
    start_task(client, focus=True)
    cards = TimerCards(now=Moment())
    card = FakeSentMessage()
    card.fail_with = discord.NotFound(type("Response", (), {"status": 404, "reason": "Not Found"})(), "gone")
    cards.watch(MEMBER_ID, card.edit, timer_embed(status_of(client)))
    clock.advance(minutes=5)

    async def get(user_id):
        return await client.use_cases.get_timer.execute(GetTimerRequest(user_id))

    asyncio.run(cards.redraw(get))
    assert cards.watched == set()


# --- Elsewhere in the journal ---------------------------------------------------------------


def test_the_session_screen_shows_the_running_timer(client, store):
    start_task(client, focus=True)
    embed = session_embed(prompt(client))
    assert "**Focus 1 of 4**" in embed.description and "/focus" in embed.description


def test_completed_focuses_show_in_the_tasks_counts(client, store, clock):
    start_task(client, focus=True)
    clock.advance(minutes=25)
    tick(client)
    embed = session_embed(prompt(client))
    assert f"{theme.TOMATO_EMOJI} 1 focus" in embed.description
