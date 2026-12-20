"""The rules of the hexagonal design and of CQRS that are easiest to break (see docs/Architecture.md)."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
BOT = ROOT / "bot"

WRITE_SIDE_PORTS = (
    "bot.core.ports.driven.entry_repository",
    "bot.core.ports.driven.profile_repository",
    "bot.core.ports.driven.achievement_repository",
    "bot.core.ports.driven.task_repository",
    "bot.core.ports.driven.pomodoro_repository",
)
READ_SIDE_PORTS = ("bot.core.ports.driven.journal_reader",)


def imported_modules(path: Path) -> set[str]:
    modules = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return modules


def python_files(folder: Path) -> list[Path]:
    return sorted(folder.rglob("*.py"))


def imports_any(path: Path, packages: tuple[str, ...]) -> set[str]:
    """The modules the file imports from any of these packages (or modules)."""
    return {
        module
        for module in imported_modules(path)
        if any(module == package or module.startswith(f"{package}.") for package in packages)
    }


def imports_of_folder(folder: Path) -> set[str]:
    """Everything the files of a use case's folder import, and the shared modules of the core they use."""
    return set().union(*(imported_modules(path) for path in python_files(folder)))


@pytest.mark.parametrize("path", python_files(BOT / "core"), ids=lambda p: str(p.relative_to(BOT)))
def test_the_core_imports_no_framework_or_database_driver(path):
    forbidden = ("discord", "sqlalchemy", "aiosqlite", "sqlite3", "fastapi", "starlette", "httpx", "uvicorn", "dotenv")
    assert imports_any(path, forbidden) == set()


@pytest.mark.parametrize("path", python_files(BOT / "core"), ids=lambda p: str(p.relative_to(BOT)))
def test_the_core_gets_the_time_only_from_the_clock_port(path):
    """So that tests can set the time, and every use case agrees on "now"."""
    source = path.read_text(encoding="utf-8")
    assert not any(call in source for call in ("datetime.now(", "date.today(", "utcnow(", "time.time(", "time.monotonic("))


@pytest.mark.parametrize(
    "path", python_files(BOT / "adapters" / "driving"), ids=lambda p: str(p.relative_to(BOT))
)
def test_the_driving_adapter_calls_the_core_only_through_driving_ports(path):
    # Only main.py imports use case classes and driven adapters.
    assert imports_any(path, ("bot.core.use_cases", "bot.adapters.driven", "bot.core.ports.driven")) == set()


@pytest.mark.parametrize(
    "path", python_files(BOT / "core" / "use_cases" / "queries"), ids=lambda p: p.parent.name
)
def test_queries_never_use_the_write_side(path):
    assert imports_any(path, WRITE_SIDE_PORTS) == set()


@pytest.mark.parametrize(
    "path", python_files(BOT / "core" / "use_cases" / "commands"), ids=lambda p: p.parent.name
)
def test_commands_never_use_the_read_side(path):
    # Nor the queries' shared helpers, which read the read side's records.
    assert imports_any(path, (*READ_SIDE_PORTS, "bot.core.use_cases.progress", "bot.core.use_cases.queries")) == set()


def test_the_queries_shared_helpers_never_use_the_write_side():
    assert imports_any(BOT / "core" / "use_cases" / "progress.py", WRITE_SIDE_PORTS) == set()


def test_the_commands_shared_helpers_never_use_the_read_side():
    for helper in ("recording.py", "access.py", "timers.py"):
        assert imports_any(BOT / "core" / "use_cases" / helper, (*READ_SIDE_PORTS, "bot.core.use_cases.progress")) == set()


def test_the_write_side_uses_sqlalchemy_and_the_read_side_plain_sql():
    for path in python_files(BOT / "adapters" / "driven" / "sqlalchemy"):
        assert imports_any(path, ("aiosqlite", "sqlite3")) == set(), path
    for path in python_files(BOT / "adapters" / "driven" / "sqlite"):
        assert imports_any(path, ("sqlalchemy",)) == set(), path


def test_every_use_case_has_its_own_folder_and_driving_port():
    for side in ("commands", "queries"):
        for folder in (BOT / "core" / "use_cases" / side).iterdir():
            if not folder.is_dir() or folder.name.startswith("__"):
                continue
            module = folder / f"{folder.name}.py"
            assert module.is_file(), module
            assert imports_any(module, (f"bot.core.ports.driving.{side}",)), module
