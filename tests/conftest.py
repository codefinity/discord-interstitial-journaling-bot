import pytest

from bot.adapters.driving.discord.use_cases import DiscordUseCases
from main import build_use_cases
from tests.fakes import (
    JOURNAL_CHANNEL_IDS,
    MEMBER_ID,
    OTHER_MEMBER_ID,
    FakeChatPlatform,
    FakeClock,
    FakeStore,
    put_task,
)


@pytest.fixture
def platform() -> FakeChatPlatform:
    return FakeChatPlatform()


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def use_cases(platform, store, clock) -> DiscordUseCases:
    """Every use case, wired as main.py wires them, to the fakes: commands to the store's write side, queries to its read side."""
    return build_use_cases(
        platform=platform,
        entries=store,
        profiles=store,
        achievements=store,
        tasks=store,
        pomodoros=store,
        reader=store,
        clock=clock,
        journal_channel_ids=JOURNAL_CHANNEL_IDS,
    )


@pytest.fixture
def on_task(store) -> dict[int, int]:
    """MEMBER and OTHER_MEMBER each have a task running (without a start entry), so they can log moments.

    Returns each member's task ID.
    """
    return {user_id: put_task(store, user_id=user_id) for user_id in (MEMBER_ID, OTHER_MEMBER_ID)}
