import pytest

from bot.adapters.driving.discord.use_cases import DiscordUseCases
from main import build_use_cases
from tests.fakes import JOURNAL_CHANNEL_IDS, FakeChatPlatform, FakeClock, FakeStore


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
        reader=store,
        clock=clock,
        journal_channel_ids=JOURNAL_CHANNEL_IDS,
    )
