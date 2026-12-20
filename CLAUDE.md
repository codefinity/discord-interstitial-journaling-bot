# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

This is a Discord bot for **interstitial journaling**: members start a task, log a few lines at every switch (what they just did, how they feel, their next tiny step) inside it, and end it, when the bot asks whether to start another; each entry is timestamped and private, with immediate rewards (XP, levels, a forgiving streak, badges). An optional visual pomodoro timer runs inside a task. It is designed to be ADHD friendly and engaging. It is written in Python. Every feature in `docs/Features.md` is built and tested, but the bot has not yet been run against a live Discord server. The specification lives in `docs/`; read it before you design anything:

- `docs/Features.md`: the behaviour the bot must have, the ADHD-friendly design, the choices made without asking the user (to confirm), and the open questions.
- `docs/Research.md`: the research behind the design, with sources.
- `docs/Architecture.md`: the hexagonal design with CQRS that you must follow (the same as the knowledge bot's, in `../discord-knowledge-bot`).
- `docs/Technology.md`: the stack (Python, discord.py, SQLAlchemy, aiosqlite, SQLite, python-dotenv, tzdata, pytest).
- `docs/Documents.md`: the user docs required. They are written: `README.md`, `docs/Configure.md`, `docs/Install.md`, `docs/Deploy.md` (systemd on Ubuntu 20.04.6), `docs/Develop.md` (the dev profile: `.env.dev`, `journal-dev.db`, the demo week, debugging) and `docs/Research.md`. Keep them in step when behaviour, settings or permissions change. The invite link in Configure.md encodes the permissions as the integer 84992 (View Channels 1024 + Send Messages 2048 + Embed Links 16384 + Read Message History 65536) with the scopes `bot applications.commands`.

## Commands

The project is managed with **uv**. Python 3.14 is pinned in `.python-version`, and `pyproject.toml` requires `>=3.14`.

```sh
uv sync                                    # create .venv and install dependencies
uv run main.py                             # run the bot (needs a .env file; see .env.example)
uv run main.py --profile dev               # run with .env.dev and journal-dev.db (docs/Develop.md)
uv run python -m scripts.seed_demo --profile dev --user <ID>   # a demo week in the dev database
uv run pytest                              # run all tests
uv run pytest tests/test_journaling.py     # run one test file
uv run pytest -k "streak"                  # run tests whose names match
```

No linter or formatter is configured. Tests call use cases with `asyncio.run`; there is no pytest-asyncio. On Windows, set `PYTHONIOENCODING=utf-8` for scripts that print emoji.

## Code layout

```
bot/core/domain/                  task.py (NewTask, Task, clean_title), entry.py (EntryKind, Mood, NewEntry, Entry, clean_text,
                                  clean_next_step), rewards.py (award_xp,
                                  Bonus, level_for), streaks.py (streak_of), achievements.py (Achievement, ACHIEVEMENTS,
                                  newly_unlocked, next_goals), nudges.py (NudgeSettings, nudge_due), pomodoro.py (Phase,
                                  PomodoroSettings, NewTimer, Timer, focus_timer, break_after, closing_time, is_late),
                                  timezones.py (resolve_timezone, local_time), profile.py (Profile), errors.py (DomainError types)
bot/core/ports/driving/commands/  journaling.py (LogEntry, DeleteEntry), tasks.py (StartTask, EndTask), settings.py (SetTimezone,
                                  SetNudges, SnoozeNudges, RecordNudgeSent, EraseJournal), pomodoro.py (SetPomodoro, StartFocus,
                                  StopTimer, FinishTimer)
bot/core/ports/driving/queries/   journaling.py (GetEntryReceipt, GetEntry, GetLogPrompt, GetDay; TaskView, TimerView), review.py
                                  (GetProgress, GetWeek, ExportJournal), settings.py (GetSettings, ListDueNudges), pomodoro.py
                                  (GetTimer, ListDueTimers; TimerStatus, DueTimer); each with its read models
bot/core/ports/driven/            write side: EntryRepository, TaskRepository, ProfileRepository, AchievementRepository,
                                  PomodoroRepository; read side:
                                  JournalReader; ChatPlatform (Discord channels, can_view_channel); Clock
bot/core/use_cases/commands/      one folder per command, implementing its port
bot/core/use_cases/queries/       one folder per query, implementing its port
bot/core/use_cases/access.py      require_journal_channel, require_viewer (commands)
bot/core/use_cases/recording.py   EntryRecorder: draft (XP, NewEntry) and saved (badges) for LogEntry, StartTask, EndTask
bot/core/use_cases/timers.py      TimerKeeper: start_focus, stop, focus_done_since (commands: StartTask, EndTask, LogEntry,
                                  StartFocus, StopTimer, and the recorder's focus bonus)
bot/core/use_cases/progress.py    member_timezone, today_for, progress_of (queries only: they read JournalReader)
bot/adapters/driving/discord/     client.py (JournalClient: events, COMMANDS, DYNAMIC_ITEMS), use_cases.py (DiscordUseCases)
bot/adapters/driving/discord/ui/  journal.py (LogButton, StartTaskModal, EndTaskModal, the task card, LogModal, DriftModal, WrapModal, receipt,
                                  NotNowButton, UndoButton, ShareButton, DayButton, /end /log /break /drift /wrap /today), review.py (ProgressButton, WeekButton, ReflectButton,
                                  ReflectModal, /progress /week), settings.py (SettingsButton, TimezoneModal, NudgeModal,
                                  PomodoroModal, export_markdown, /settings /export), nudges.py (Nudger, NudgeButton),
                                  pomodoro.py (TimerButton, the timer card, TimerCards, Ticker, RingButton, /focus), home.py (card, /show
                                  /journal), channel_card.py (ChannelCards), hints.py (LogHints), messages.py (guard, begin,
                                  present, explain() for every DomainError), theme.py (colours, emoji, wording helpers)
bot/adapters/driven/discord/      chat_platform.py (ChatPlatform)
bot/adapters/driven/sqlalchemy/   WRITE side: database.py (engine, create_all, to_column/from_column), models.py (THE
                                  schema), one module per port
bot/adapters/driven/sqlite/       READ side: journal_reader.py (plain SQL over aiosqlite, PRAGMA query_only)
bot/adapters/driven/system/       clock.py (SystemClock)
main.py                           composition root: read_env, load_settings, check_separate, build_use_cases, run
scripts/seed_demo.py              dev tool (its own composition root): logs a demo week through LogEntry with a moving
                                  clock and a trusted ChatPlatform; requires --profile; refuses a member with entries
tests/                            fakes.py + conftest.py (FakeChatPlatform, FakeClock, FakeStore behind all five storage
                                  ports; the use_cases fixture is main.build_use_cases over the fakes); database.py
                                  (with_adapters: real adapters over a temp SQLite file, always closed); discord_fakes.py
                                  (FakeInteraction, FakeClient, FakeTextChannel) for test_discord_flows.py;
                                  test_discord_ui.py (Discord limits, custom IDs, explain coverage, channel card, hints);
                                  test_tasks.py (task use cases), test_task_flows.py (tasks through Discord, without the
                                  on_task fixture that the older test files use to have a task running); test_pomodoro.py
                                  (timer use cases and rules), test_pomodoro_store.py (real database, end to end),
                                  test_pomodoro_flows.py (the timer through Discord)
```

All ports are async ABCs. A new use case is either a command or a query, and needs a driving port, an implementation in `use_cases/commands/<name>/` or `use_cases/queries/<name>/` (the folder's `__init__.py` re-exports the class), a field in `DiscordUseCases`, wiring in `main.build_use_cases`, and its `DomainError` types in `domain/errors.py` with a message in `ui/messages.explain` (`tests/test_discord_ui.py` fails if one is missing). Driving adapters import only driving ports, request types, read models and domain types.

## Architecture

`docs/Architecture.md` has the full design. These are the rules that are easiest to break; `tests/test_architecture.py` checks the first three:

- **The core stays pure.** `bot/core/` must not import `discord`, `sqlalchemy`, `aiosqlite`, `sqlite3` or `dotenv`, and gets the time only from the `Clock` port. Test use cases with the fakes in `tests/fakes.py`.
- **CQRS, by the user's choice: SQLAlchemy for the write side, plain SQL for the read side.** Commands use only the write ports, implemented with the SQLAlchemy ORM in `adapters/driven/sqlalchemy/`. Queries use only `JournalReader` (plain SQL over aiosqlite in `adapters/driven/sqlite/`), `ChatPlatform` and `Clock`. Commands never import `use_cases/progress.py` (it reads the read side). Don't use SQLAlchemy in the read side or raw SQL in the write side.
- **Commands return at most an ID; queries return read models.** `LogEntry`, `StartTask` and `EndTask` return the entry's ID and the UI then asks `GetEntryReceipt` for the receipt. The read connection is `PRAGMA query_only`.
- **The write side owns the schema.** `Database.open` first raises `OutdatedDatabase`, touching nothing, if an existing table lacks a model's column (`main.main` turns it into a message); otherwise it runs `create_all`, which adds missing tables but never alters existing ones. When you change a table, change the read side's SQL too (`tests/test_sqlite_journal_reader.py` runs it against the models' tables); existing databases are not migrated (no Alembic).
- **One database, two connections.** `database.py` turns on `foreign_keys` and WAL for every write connection. `main.run` opens the write side first, because it creates the tables. Times are stored as naive UTC (`to_column`/`from_column`); the read side parses them with `datetime.fromisoformat` and attaches UTC.
- **Checks live in the use cases.** Every command that names a channel calls `access.require_journal_channel` and `require_viewer`, which ask Discord through `ChatPlatform`. The UI's `guard()` is only the quick "wrong channel" reply.
- **Discord owns servers, channels, members and permissions.** Ask `ChatPlatform` each time; don't copy them into the database.

## Domain rules (from `docs/Features.md`)

- **Journal channels** are the text channels in `JOURNAL_CHANNEL_IDS` (several servers allowed). The bot works nowhere else; a thread counts as its parent. **One journal per member** across channels; an entry stores its channel and server.
- **Tasks** (`task.py`): a task is the parent of the entries logged while it runs. One running task per member (`ended_at` NULL). `StartTask` writes the task (title 1-200, one line) and its START entry (no text; next_step = the first step); `EndTask` sets `ended_at` and writes the END entry (text = what got done, all optional). Notes, breaks and drifts need a running task (`NoTaskRunning`); an end naming a task_id that isn't running is `NoTaskRunning`.
- **Recent tasks**: `GetLogPrompt` adds `recent_tasks`, the names of the member's last `RECENT_TASKS` (20) tasks, each once, newest first (`JournalReader.recent_task_titles`). `StartTaskModal` offers them in a select (not the task a switch ends; at most 25, Discord's limit); a pick wins over the text box, which is then optional. Nothing new is stored: tasks are kept anyway.
- **Switching**: Start a task always asks the name. During a task, the start form passes `ending_task_id`, and `StartTask` ends that task (a bare END entry, its own XP and badges) and starts the new one at the same moment. `domain.task.is_switch` recognises a switch by that shared moment (an END then a START with equal `logged_at`): `GetEntryReceipt` folds the END's XP and badges into the start's receipt (`switched_from`), and undoing the START reopens the ended task. A running task other than `ending_task_id` (the form is stale) is `TaskAlreadyRunning`. It is two transactions (end, then start), not one. Wraps and reflections have no task. Tasks never end on their own.
- **Pomodoro timer** (`pomodoro.py`): off by default (`pomodoro_settings` row absent = defaults 25/5/15, not offered). Lengths: focus (15, 20, 25, 30, 45, 50), short break (3, 5, 10), long break (10, 15, 20, 30) after every `FOCUSES_PER_ROUND` (4)-th focus of a task. A timer (phase focus/short_break/long_break) belongs to a task; one live timer per member (`closed_at` NULL). A focus's round = completed focuses of the task % 4 + 1. Closing sets `closed_at = min(now, ends_at)`, so a timer ran its full length exactly when `closed_at == ends_at` (`ran_full_length`). `StartTask(focus=True)` starts a focus; ending or switching the task stops the timer, and a BREAK entry stops a focus (not a pomodoro break). `StartFocus` closes a live break (skip) and returns the id of a live focus of the same task instead of starting another. The `Ticker` (every 30 s) calls `ListDueTimers` then `FinishTimer`: a focus that ran out closes and starts its break at the focus's `ends_at` (unless the task ended or it is late, more than `LATE_LIMIT` = 10 min); a break starts nothing. Late timers close without a ring. Rings never name the task. `GetLogPrompt.focus_done` (a completed focus, or a live one whose time is up, after the last entry) makes the log form ask what it got done.
- **Entry kinds**: note, break, drift, wrap, reflect, start, end. Notes, wraps and reflections need text (1-1000); next step optional (1-200, one line); mood 1-5 optional. Entries store `logged_at` (UTC), `local_day` and `utc_offset_minutes` at log time, so a timezone change never moves old entries.
- **XP** (`rewards.py`): base note 10, break 4, drift 6, start 10, end 15, wrap 20, reflect 30; bonuses next step +5, feeling +3, first today +10, comeback (previous entry ≥3 local days earlier) +20, focus (a note or an end after a focus completed since the previous entry, `TimerKeeper.focus_done_since`) +5; the same kind within 60 s earns 1 XP, and so does an end within 60 s of its task's start. Stored on the entry with its bonuses. Total XP = entries' XP + badges' XP (read side `_TOTALS_SQL`).
- **Levels**: level n needs 100 + 50(n-1) XP to advance; 15 titles, then the last numbered.
- **Streak** (`streaks.py`): active local days; a gap of one missed day keeps it, two consecutive missed days end it. `at_risk` when yesterday was missed but the streak is alive.
- **Badges** (`achievements.py`): 19, unlocked in `LogEntry` from counts after the entry, recorded once (PK user, code), kept with `entry_id` set NULL if the entry is deleted. `next_goals` offers the lowest locked badge per counted metric, nearest first, skipping ones already reached.
- **Nudges** (`nudges.py`): opt-in; interval in (15, 30, 45, 60, 90, 120, 180); hours on the member's clock (start == end means all day; start > end crosses midnight). Due when within hours, not snoozed, and now − max(last entry, last nudge) ≥ interval × min(1 + ignored, 3). Turning them on sets `last_nudged_at`, so the first waits a full interval. `RecordNudgeSent` increments `ignored_nudges` (even if posting failed); `LogEntry` resets it. Nudges go to the channel where they were turned on, only if it is still in `JOURNAL_CHANNEL_IDS` and the member can see it, and never while a timer runs (`NudgeCandidate.timer_running`).
- **Undo and erase**: members delete their own entries (another's is `EntryNotFound`). Undoing a START deletes its task only if nothing else is in it (and reopens the task a switch ended); undoing an END reopens its task only if no other task runs (else `CannotUndoTask`). Undoing a START deletes the task's timers (ON DELETE CASCADE). Erase deletes achievements, entries, timers, tasks, pomodoro settings and profile in one transaction.
- **Timezone**: None means UTC. `resolve_timezone` accepts IANA names (any case), aliases (PST, IST, cities such as Mumbai), city names matched against IANA zones, and offsets (`UTC+5:30` stored as `UTC+05:30`, -12..+14, minutes 0/15/30/45).

## discord.py details that matter here

- Every button is a `DynamicItem` with a template (see Architecture.md for the custom IDs), registered with `add_dynamic_items` in `setup_hook`. `Show.NEW` answers with a new ephemeral message (`defer(ephemeral=True, thinking=True)` then `followup.send`); `Show.EDIT` redraws the clicked card (`defer()` then `edit_original_response`), also from a modal opened on that card.
- **Modals** (`StartTaskModal`, `EndTaskModal`, `LogModal`, `DriftModal`, `WrapModal`, `ReflectModal`, `TimezoneModal`, `NudgeModal`, `PomodoroModal`) use `discord.ui.Label` with text inputs, string selects, radio groups and a checkbox (discord.py 2.7+; at most 5 labels: the start form with recent tasks and the timer on uses all 5). The mood is a `RadioGroup` (`mood_choice`, `required=False`; Discord allows no buttons in a modal), its labels starting with the mood's emoji, since radio options have no emoji field. They keep the default random custom ID and `MODAL_TIMEOUT`. A modal must be sent as the first response, so read what it needs (e.g. `GetLogPrompt`, which also says which task runs) quickly before `send_modal`. `EndTaskModal` carries its task_id, so a stale form can't end a newer task. `DriftModal` offers `theme.DISTRACTIONS` (up to 3 picks); `drift_text` saves the picks, then the typed words, as the drift's text, and the text box's `max_length` leaves room for the longest picks.
- **Send a view only from the module that handles its buttons**, and **don't call `view.stop()`** on these views (it can unregister the dynamic items).
- discord.py only logs exceptions from a DynamicItem's callback, so each callback catches `Exception` and calls `report_failure`. Slash command errors go through `tree.error`.
- Embeds must fit Discord's limits (field values ≤ 1024: the receipt names badges instead of describing them when many unlock at once; the day view keeps the newest lines within `DESCRIPTION_BUDGET`). `tests/test_discord_ui.py` checks the largest cases.
- Intents: `guilds`, `guild_messages` (that a message was posted, for the card and the hint; not its text) and `members` (**privileged**; `main.main` turns `PrivilegedIntentsRequired` into a message).
- The `Nudger` is an asyncio task started in `setup_hook`; it waits for ready, then runs `send_due` every 60 s. Nudges use `AllowedMentions(users=[member])` and `delete_after=1200`.
- The pomodoro `Ticker` works the same way every 30 s; rings use `delete_after=1800`. A timer card is sent with `followup.send(..., wait=True)` so the `TimerCards` registry can edit it (or the clicked card, through `edit_original_response`) as the timer runs, but only for 14 minutes: Discord lets a bot edit an ephemeral message for 15 minutes after the interaction. It edits only when the title or description changed. `ui/journal.receipt_view` imports `TimerButton` inside `timer_buttons`, because `ui/pomodoro.py` imports `ui/journal.py`.

## Database schema

Defined in `bot/adapters/driven/sqlalchemy/models.py`, created by `Database.open`:

- `profiles`: `user_id` BIGINT PK, `timezone`, `nudge_interval_minutes` (NULL = off), `nudge_start_hour`, `nudge_end_hour`, `nudge_channel_id`, `last_nudged_at`, `snoozed_until`, `ignored_nudges`, `created_at`. CHECKs: hours 0-23, interval > 0, interval NULL or channel set, ignored ≥ 0.
- `tasks`: `id` PK, `user_id` FK profiles, `guild_id`, `channel_id`, `title` (1-200), `started_at`, `ended_at` (NULL = running). CHECKs on title and ended_at ≥ started_at. Unique partial index on `user_id` WHERE `ended_at` IS NULL (one running task); index (`user_id`, `started_at`).
- `entries`: `id` PK, `user_id` FK profiles, `task_id` FK tasks ON DELETE CASCADE, `guild_id`, `channel_id`, `kind`, `text`, `next_step`, `mood`, `logged_at`, `local_day`, `utc_offset_minutes`, `xp`, `bonuses` (comma-separated). CHECKs on kind, mood, lengths, text required by kind, xp, offset, and `ck_entries_task` (task_id NULL exactly for wrap and reflect). Indexes (`user_id`, `local_day`), (`user_id`, `logged_at`) and `task_id`.
- `achievements`: PK (`user_id` FK profiles, `code`), `entry_id` FK entries ON DELETE SET NULL, `xp`, `unlocked_at`. CHECK on code. Index on `entry_id`.
- `pomodoro_settings`: `user_id` PK FK profiles, `enabled`, `focus_minutes`, `short_break_minutes`, `long_break_minutes` (CHECK > 0).
- `timers`: `id` PK, `user_id` FK profiles, `task_id` FK tasks ON DELETE CASCADE, `guild_id`, `channel_id` (where it rings), `phase`, `round` (1-4), `started_at`, `ends_at`, `closed_at` (NULL = running). CHECKs on phase, round, `ends_at > started_at`, and `closed_at` between them. Unique partial index on `user_id` WHERE `closed_at` IS NULL (one running timer); indexes `task_id` and (`user_id`, `started_at`). Both tables came after the first release: `create_all` adds them to an existing database, so no reset is needed.

## Configuration and deployment

- Settings come from `.env` (ignored by git): `DISCORD_TOKEN`, `JOURNAL_CHANNEL_IDS` (comma-separated; `main.parse_channel_ids`), and optionally `DATABASE_PATH` (default `journal.db`, relative to the working directory). Environment variables win over the file.
- **Profiles**: `--profile NAME` reads only `.env.NAME` and defaults the database to `journal-NAME.db`; `check_separate` refuses a profile whose database is `.env`'s. `load_settings` takes `environ` and `directory` so tests don't touch `os.environ`.
- **Debugging uses `.env.dev`**: every configuration in `.vscode/launch.json` sets `envFile` to `${workspaceFolder}/.env.dev` (the bot also gets `--profile dev`), and `.vscode/settings.json` sets `python.envFile` to it and `python.terminal.useEnvFile` to false. `tests/test_dev_environment.py` checks this.
- The deployment target is **Ubuntu 20.04.6 LTS** as a systemd service (`journalbot`), with Python 3.14 provisioned by `uv python install`. The bot needs no inbound ports.
