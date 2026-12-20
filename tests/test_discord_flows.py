"""The Discord UI's flows with fake interactions: buttons, forms, commands, and what the member sees (no Discord)."""

import asyncio
from datetime import timedelta

import discord
import pytest

from bot.adapters.driving.discord.ui.home import journal_command
from bot.adapters.driving.discord.ui.journal import (
    DayButton,
    LogButton,
    LogModal,
    ShareButton,
    UndoButton,
    WrapModal,
    break_command,
    log_command,
)
from bot.adapters.driving.discord.ui.messages import Show
from bot.adapters.driving.discord.ui.nudges import NudgeButton, Nudger
from bot.adapters.driving.discord.ui.review import ReflectModal, progress_command, week_command
from bot.adapters.driving.discord.ui.settings import (
    Action,
    NudgeModal,
    SettingsButton,
    TimezoneModal,
    export_command,
    settings_command,
)
from bot.core.domain.entry import EntryKind, Mood
from bot.core.domain.nudges import NudgeSettings
from bot.core.ports.driving.queries.settings import GetSettingsRequest
from tests.discord_fakes import FakeInteraction, FakeMessage, FakeTextChannel, connect
from tests.fakes import CHANNEL_ID, HIDDEN_CHANNEL_ID, MEMBER_ID, OTHER_MEMBER_ID, PLAIN_CHANNEL_ID, START, put_entry


@pytest.fixture
def client(platform, store, clock):
    return connect(platform, store, clock, FakeTextChannel(CHANNEL_ID))


def interact(client, action, *, user_id=MEMBER_ID, channel_id=CHANNEL_ID, channel=None, message=None):
    """Run action(interaction) for a member's click, form or command, and return the interaction."""
    interaction = FakeInteraction(client, user_id, channel_id=channel_id, channel=channel, message=message)
    asyncio.run(action(interaction))
    return interaction


def click(client, make_button, **kwargs):
    async def action(interaction):
        await make_button().callback(interaction)

    return interact(client, action, **kwargs)


def submit(client, make_modal, fill, **kwargs):
    """Fill a form as the member would, and send it."""

    async def action(interaction):
        modal = make_modal()
        fill(modal)
        await modal.on_submit(interaction)

    return interact(client, action, **kwargs)


def typed(text_input, value):
    text_input._value = value


def picked(select, *values):
    select._values = list(values)


def receipt_title(interaction):
    [(_, sent)] = interaction.followup.sent
    assert sent["ephemeral"] is True
    return sent["embed"].title


def custom_ids(view):
    return [item.custom_id for item in view.children]


# --- The bot only works in journal channels ---------------------------------------------


@pytest.mark.parametrize(
    "make_button",
    [
        lambda: LogButton(EntryKind.NOTE),
        lambda: LogButton(EntryKind.BREAK),
        lambda: DayButton(None, Show.NEW),
        lambda: SettingsButton(Action.OPEN, Show.NEW),
        lambda: UndoButton(1),
    ],
)
def test_buttons_outside_the_journal_channels_only_say_where_the_bot_works(client, store, make_button):
    interaction = click(client, make_button, channel_id=PLAIN_CHANNEL_ID)
    [text] = interaction.replies()
    assert "only work in the journal channels" in text and f"<#{CHANNEL_ID}>" in text
    assert interaction.response.modal is None
    assert store.entries == {}


@pytest.mark.parametrize("command", [log_command, break_command, settings_command, progress_command, week_command, journal_command, export_command])
def test_commands_outside_the_journal_channels_only_say_where_the_bot_works(client, command):
    interaction = interact(client, command.callback, channel_id=PLAIN_CHANNEL_ID)
    assert "only work in the journal channels" in interaction.replies()[0]


def test_a_member_who_cannot_see_the_channel_is_told_kindly(client, store):
    interaction = click(client, lambda: LogButton(EntryKind.BREAK), channel_id=HIDDEN_CHANNEL_ID)
    assert "can't see that journal channel" in interaction.replies()[0]
    assert store.entries == {}


# --- Logging ------------------------------------------------------------------------------


def test_log_a_moment_opens_the_form_where_they_left_off(client, store, clock):
    put_entry(store, kind=EntryKind.BREAK, text=None, at=START)
    clock.advance(minutes=18)
    interaction = click(client, lambda: LogButton(EntryKind.NOTE))
    modal = interaction.response.modal
    assert isinstance(modal, LogModal)
    assert modal.title == "\N{HOT BEVERAGE} Welcome back from your break"
    assert "18 min" in modal.children[0].description


def test_sending_the_form_logs_the_moment_and_shows_the_receipt(client, store):
    def fill(modal):
        typed(modal.text_input, "Sent the invoice")
        typed(modal.next_input, "open the pricing email")
        picked(modal.mood_input, str(int(Mood.GOOD)))

    interaction = submit(client, lambda: LogModal(CHANNEL_ID, _no_prompt()), fill)
    [entry] = store.entries.values()
    assert (entry.text, entry.next_step, entry.mood) == ("Sent the invoice", "open the pricing email", Mood.GOOD)
    assert interaction.response.deferred == {"ephemeral": True, "thinking": True}
    assert receipt_title(interaction) == "\N{MEMO} Moment logged"
    [(_, sent)] = interaction.followup.sent
    assert "journal:share:1" in custom_ids(sent["view"]) and "journal:undo:1" in custom_ids(sent["view"])
    assert "journal:settings:timezone:new" in custom_ids(sent["view"])  # their timezone isn't set yet


def test_a_form_left_without_a_feeling_still_logs(client, store):
    def fill(modal):
        typed(modal.text_input, "Wrapped it")
        typed(modal.next_input, "")
        picked(modal.mood_input)

    submit(client, lambda: WrapModal(CHANNEL_ID), fill)
    [entry] = store.entries.values()
    assert (entry.kind, entry.next_step, entry.mood) == (EntryKind.WRAP, None, None)


def test_a_break_is_one_tap(client, store):
    interaction = click(client, lambda: LogButton(EntryKind.BREAK))
    assert [entry.kind for entry in store.entries.values()] == [EntryKind.BREAK]
    assert interaction.response.modal is None
    assert receipt_title(interaction) == "\N{HOT BEVERAGE} Break started"
    [(_, sent)] = interaction.followup.sent
    back = sent["view"].children[0]
    assert (back.custom_id, back.item.label) == ("journal:log:note", "I'm back")


def test_log_with_text_skips_the_form(client, store):
    async def action(interaction):
        await log_command.callback(interaction, did="Reviewed PR #12", next_step="reply to comments")

    interaction = interact(client, action)
    [entry] = store.entries.values()
    assert (entry.text, entry.next_step) == ("Reviewed PR #12", "reply to comments")
    assert receipt_title(interaction) == "\N{MEMO} Moment logged"


def test_log_without_text_opens_the_form(client):
    interaction = interact(client, log_command.callback)
    assert isinstance(interaction.response.modal, LogModal)


def test_a_refused_entry_says_why(client, store):
    async def action(interaction):
        await log_command.callback(interaction, did="x", next_step="y" * 300)

    interaction = interact(client, action)
    assert "Keep the next step tiny" in interaction.replies()[0]
    assert store.entries == {}


def test_the_weekly_reflection_is_saved_as_an_entry(client, store):
    def fill(modal):
        typed(modal.plus_input, "Logged most days")
        typed(modal.minus_input, "  ")
        typed(modal.next_input, "walk after lunch")

    interaction = submit(client, lambda: ReflectModal(CHANNEL_ID), fill)
    [entry] = store.entries.values()
    assert (entry.kind, entry.text, entry.next_step) == (EntryKind.REFLECT, "\N{HEAVY PLUS SIGN} Logged most days", "walk after lunch")
    assert receipt_title(interaction) == "\N{MIRROR} Reflection saved"


# --- Undo and Share -------------------------------------------------------------------------


def test_undo_removes_the_entry_in_place(client, store):
    entry_id = put_entry(store)
    interaction = click(client, lambda: UndoButton(entry_id))
    assert store.entries == {}
    assert interaction.response.deferred == {}
    [edit] = interaction.edits
    assert edit["content"].startswith("\N{LEFTWARDS ARROW WITH HOOK} Undone") and edit["embed"] is None and edit["view"] is None


def test_no_one_can_undo_someone_elses_entry(client, store):
    entry_id = put_entry(store, user_id=OTHER_MEMBER_ID)
    interaction = click(client, lambda: UndoButton(entry_id))
    assert "couldn't find that entry" in interaction.replies()[0]
    assert entry_id in store.entries


def test_share_posts_the_entry_for_everyone(client, store):
    channel = client.get_channel(CHANNEL_ID)
    entry_id = put_entry(store, text="Shipped the release!", next_step="celebrate")
    interaction = click(client, lambda: ShareButton(entry_id), channel=channel)
    [post] = channel.sent
    assert "Shipped the release!" in post.embed.description
    assert post.embed.author.name.startswith(f"member{MEMBER_ID}")
    assert "Shared!" in interaction.replies()[0]
    assert client.channel_cards.arrived == [CHANNEL_ID]


def test_no_one_can_share_someone_elses_entry(client, store):
    channel = client.get_channel(CHANNEL_ID)
    entry_id = put_entry(store, user_id=OTHER_MEMBER_ID)
    click(client, lambda: ShareButton(entry_id), channel=channel)
    assert channel.sent == []


# --- The day, progress, the week ------------------------------------------------------------


def test_my_day_shows_the_timeline(client, store):
    put_entry(store, text="Morning pages")
    interaction = click(client, lambda: DayButton(None, Show.NEW, label="My day"))
    [embed] = interaction.shown_embeds()
    assert "Morning pages" in embed.description


def test_the_day_arrows_redraw_the_card_in_place(client, store):
    put_entry(store, text="Yesterday's work", at=START - timedelta(days=1))
    interaction = click(client, lambda: DayButton((START - timedelta(days=1)).date(), Show.EDIT))
    [edit] = interaction.edits
    assert "Yesterday's work" in edit["embed"].description
    arrows = edit["view"].children[:2]
    assert [arrow.item.disabled for arrow in arrows] == [False, False]


def test_progress_and_week_cards(client, store):
    put_entry(store)
    progress = interact(client, progress_command.callback)
    week = interact(client, week_command.callback)
    assert progress.shown_embeds()[0].title == "\N{TROPHY} Your journey"
    assert week.shown_embeds()[0].title == "\N{BAR CHART} Your week"


def test_journal_shows_the_method_and_every_button(client):
    interaction = interact(client, journal_command.callback)
    [(_, sent)] = interaction.response.sent
    assert sent["ephemeral"] is True
    assert "journal:log:note" in custom_ids(sent["view"])


# --- Settings ---------------------------------------------------------------------------------


def settings_of(client, user_id=MEMBER_ID):
    return asyncio.run(client.use_cases.get_settings.execute(GetSettingsRequest(user_id)))


def test_settings_card(client):
    interaction = interact(client, settings_command.callback)
    [embed] = interaction.shown_embeds()
    assert "Not set" in embed.fields[0].value


def test_setting_the_timezone_redraws_the_card(client):
    interaction = submit(client, lambda: TimezoneModal(Show.EDIT, None), lambda modal: typed(modal.timezone_input, "kolkata"))
    assert settings_of(client).timezone == "Asia/Kolkata"
    [edit] = interaction.edits
    assert "Asia/Kolkata" in edit["embed"].fields[0].value


def test_an_unknown_timezone_is_explained(client):
    interaction = submit(client, lambda: TimezoneModal(Show.NEW, None), lambda modal: typed(modal.timezone_input, "Narnia"))
    assert "don't recognise" in interaction.replies()[0]
    assert settings_of(client).timezone is None


def set_nudges_in_form(client, interval, start="9", end="18"):
    current = settings_of(client)

    def fill(modal):
        picked(modal.interval, interval)
        picked(modal.start, start)
        picked(modal.end, end)

    return submit(client, lambda: NudgeModal(Show.EDIT, current), fill)


def test_turning_nudges_on_from_the_form(client):
    interaction = set_nudges_in_form(client, "90", "8", "20")
    assert "Every 90 min" in interaction.edits[0]["embed"].fields[1].value
    settings = settings_of(client)
    assert (settings.nudges, settings.nudge_channel_id) == (NudgeSettings(90, 8, 20), CHANNEL_ID)


def test_turning_nudges_off_from_the_form(client):
    set_nudges_in_form(client, "60")
    set_nudges_in_form(client, "off")
    assert not settings_of(client).nudges.enabled


def test_erasing_asks_first(client, store):
    put_entry(store)
    asking = click(client, lambda: SettingsButton(Action.ERASE))
    assert asking.response.edited["embed"].title.startswith("\N{WARNING SIGN}")
    assert store.entries

    erased = click(client, lambda: SettingsButton(Action.ERASE_CONFIRM))
    assert store.entries == {} and store.profiles == {}
    assert erased.edits[0]["embed"].title == "\N{WASTEBASKET} Your journal is erased"


def test_export_sends_a_markdown_file(client, store):
    put_entry(store, text="Line one\nLine two")
    interaction = interact(client, export_command.callback)
    [(content, sent)] = interaction.followup.sent
    assert "1 entries" in content
    assert sent["file"].filename.endswith(".md")
    text = sent["file"].fp.read().decode("utf-8")
    assert "Line one\n  Line two" in text


def test_an_empty_journal_has_nothing_to_export(client):
    interaction = interact(client, export_command.callback)
    [(content, sent)] = interaction.followup.sent
    assert "nothing to export" in content and "file" not in sent


# --- Nudges ----------------------------------------------------------------------------------


def turn_on_nudges(client, store):
    set_nudges_in_form(client, "60", "0", "0")  # all day


def test_the_nudger_posts_due_nudges_with_a_mention_only_for_the_member(client, store, clock):
    turn_on_nudges(client, store)
    clock.advance(minutes=60)
    asyncio.run(Nudger(client).send_due())
    [post] = client.get_channel(CHANNEL_ID).sent
    assert f"<@{MEMBER_ID}>" in post.content
    assert post.allowed_mentions.users[0].id == MEMBER_ID and post.allowed_mentions.everyone is False
    assert post.delete_after > 0
    assert [item.custom_id for item in post.view.children] == [
        f"journal:nudge:{MEMBER_ID}:log",
        f"journal:nudge:{MEMBER_ID}:break",
        f"journal:nudge:{MEMBER_ID}:snooze",
    ]
    assert store.profiles[MEMBER_ID].ignored_nudges == 1
    asyncio.run(Nudger(client).send_due())  # not again right away
    assert len(client.get_channel(CHANNEL_ID).sent) == 1


def test_a_nudge_that_cannot_be_posted_still_counts_so_it_backs_off(client, store, clock):
    turn_on_nudges(client, store)
    clock.advance(minutes=60)
    client.get_channel(CHANNEL_ID).fail_with = discord.Forbidden(_response(403), "Missing Permissions")
    asyncio.run(Nudger(client).send_due())
    assert store.profiles[MEMBER_ID].ignored_nudges == 1


def test_a_nudge_is_only_for_the_member_it_nudges(client, store):
    interaction = click(client, lambda: NudgeButton(MEMBER_ID, "break"), user_id=OTHER_MEMBER_ID, message=FakeMessage())
    assert "for someone else" in interaction.replies()[0]
    assert store.entries == {}


def test_answering_a_nudge_with_a_break_logs_it_and_clears_the_nudge(client, store):
    nudge = FakeMessage()
    interaction = click(client, lambda: NudgeButton(MEMBER_ID, "break"), message=nudge)
    assert [entry.kind for entry in store.entries.values()] == [EntryKind.BREAK]
    assert receipt_title(interaction) == "\N{HOT BEVERAGE} Break started"
    assert nudge.deleted


def test_answering_a_nudge_with_a_moment_clears_it_once_logged(client, store):
    nudge = FakeMessage()
    interaction = click(client, lambda: NudgeButton(MEMBER_ID, "log"), message=nudge)
    modal = interaction.response.modal
    assert isinstance(modal, LogModal) and not nudge.deleted

    async def send(interaction):
        typed(modal.text_input, "Back to the essay")
        picked(modal.mood_input)
        await modal.on_submit(interaction)

    interact(client, send)
    assert nudge.deleted


def test_snoozing_a_nudge(client, store, clock):
    turn_on_nudges(client, store)
    nudge = FakeMessage()
    click(client, lambda: NudgeButton(MEMBER_ID, "snooze"), message=nudge)
    assert settings_of(client).snoozed_until == clock.now() + timedelta(hours=1)
    assert nudge.deleted


# --- When something breaks ---------------------------------------------------------------------


def test_an_unexpected_error_is_reported_kindly(client):
    def broken(*args, **kwargs):
        raise RuntimeError("database is on fire")

    client.use_cases.log_entry.execute = broken
    interaction = click(client, lambda: LogButton(EntryKind.DRIFT))
    assert "Something went wrong on my side" in interaction.replies()[0]


def _no_prompt():
    from bot.core.ports.driving.queries.journaling import LogPrompt

    return LogPrompt(last=None, first_today=True, since_last=None)


def _response(status):
    from types import SimpleNamespace

    return SimpleNamespace(status=status, reason="Forbidden")
