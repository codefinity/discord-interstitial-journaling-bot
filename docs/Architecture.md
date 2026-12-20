# Architecture to be followed

The bot follows the architecture of the knowledge bot: a hexagonal design with CQRS, with SQLAlchemy for the write side and plain SQL for the read side.

## Hexagonal Architecture

The core holds the business logic and defines ports (interfaces) for everything it needs from outside. Adapters connect the core to the outside world:

```
                                              ┌── Discord (channels, members, permissions)
Discord ──> Driving adapter -> Core -> Driven adapters ─┤── System clock
                                              ├── Write side: SQLAlchemy ─┐
                                              └── Read side: plain SQL ───┴─ one SQLite database
```

The core never imports `discord`, `sqlalchemy`, `aiosqlite`, `sqlite3` or `dotenv`, and never reads the clock itself. `tests/test_architecture.py` checks this.

## Driving Adapter: Discord (`adapters/driving/discord/`)

The only driving adapter. It calls the core only through driving ports; it never imports use case classes, driven ports or driven adapters. Only `main.py` does.

- Event handlers (`client.py`):
  - The bot starts (`setup_hook`): register the buttons, sync the slash commands, start the nudger and the pomodoro ticker.
  - The bot connects (`on_ready`): log which journal channels it can see, and make the card the newest message of each.
  - A message is posted in a journal channel (`on_message`): move the card below it once the channel is quiet, and reply to its author with the privacy hint (at most once a day per member and channel).
- UI (`ui/`):
  - `journal.py`: the task forms (`StartTaskModal`, `EndTaskModal`) the log forms (`LogModal`, `DriftModal`, `WrapModal`), the one-tap break, the receipt with Undo, Share and, on a task's end, Start another task or Not now, the day view, and `/end`, `/log`, `/break`, `/drift`, `/wrap`, `/today`.
  - `review.py`: `/progress`, `/week` and the reflection form (`ReflectModal`).
  - `settings.py`: `/settings`, its forms (`TimezoneModal`, `NudgeModal`, `PomodoroModal`), `/export` and erase.
  - `nudges.py`: the `Nudger` task, which asks `ListDueNudges` every minute and posts each nudge, and the nudge's buttons.
  - `pomodoro.py`: the visual timer card and its buttons (`TimerButton`), `/focus`, `TimerCards` (the cards members look at, redrawn while Discord lets the bot edit them), and the `Ticker` task, which every 30 seconds asks `ListDueTimers`, closes each timer with `FinishTimer`, and rings its member in the channel (`RingButton`).
  - `home.py`: the channel card's content (the first screen), `/start` (that screen, privately, with the member's running task: on a break or drifted, and its moments, breaks and drifts) and `/journal`.
  - `channel_card.py`: keeps the card the newest message of each journal channel (`ChannelCards`).
  - `hints.py`: the privacy hint (`LogHints`).
  - `messages.py`: replies, `guard()` (the check that keeps the bot in its channels) and `explain()`, the message for every refusal.
  - `theme.py`: colours, emoji, encouragements, and how times, durations and dates read.

Every button is a `DynamicItem` whose custom ID carries what it acts on (`journal:log:<note|break|drift|wrap|start|end>`, `journal:later:<entry_id>` (Not now, on a task's end), `journal:undo:<entry_id>`, `journal:share:<entry_id>`, `journal:day:<today|YYYYMMDD>:<new|edit>`, `journal:progress:<new|edit>`, `journal:week:<new|edit>`, `journal:reflect`, `journal:settings:<action>:<new|edit>`, `journal:nudge:<user_id>:<log|break|snooze>`, `journal:timer:<show|focus|stop>:<new|edit>` (the timer card), `journal:pomodoro:<user_id>:<focus|log|end>` (a timer's ring)), registered in `setup_hook`, so buttons keep working after a restart. `new` answers with a new private message; `edit` redraws the card that was clicked. The forms (modals) are kept in memory by discord.py, under a random custom ID, for an hour.

Discord lets a bot show a message to one member alone (ephemeral) only in reply to that member's interaction, and has no event for a member opening a text channel. So each journal channel has a public card with the buttons, kept as its newest message, and every reply to a click is ephemeral. The card and the hint call no use case.

## Core

- `domain/`: the rules, as plain Python with no I/O.
  - `task.py`: a task (`NewTask`, `Task`), the parent of the entries logged while it runs, and its title rule (`clean_title`).
  - `entry.py`: entry kinds (note, break, drift, wrap, reflect, start, end; which ones live in a task), moods, `NewEntry`, `Entry`, and the text rules (`clean_text`, `clean_next_step`).
  - `rewards.py`: XP and bonuses (`award_xp`), and levels (`level_for`).
  - `streaks.py`: the forgiving streak (`streak_of`).
  - `achievements.py`: the badges, which ones an entry unlocks (`newly_unlocked`), and the nearest ones (`next_goals`).
  - `nudges.py`: nudge settings and when a nudge is due (`nudge_due`, with back-off).
  - `pomodoro.py`: the timer's settings and lengths, a focus and the break after it (`focus_timer`, `break_after`, a long break after every fourth focus of a task), when a closed timer really ended (`closing_time`), and when a timer is too late to announce (`is_late`).
  - `timezones.py`: what members type as a timezone (`resolve_timezone`), and local time.
  - `profile.py`: a member's settings. `errors.py`: the `DomainError` types.
- `ports/`: the interfaces the core defines. Every method is async, because discord.py runs on asyncio and a blocking call would stall everything else.
  - `driving/commands/`: `journaling.py` (LogEntry, DeleteEntry), `tasks.py` (StartTask, EndTask), `settings.py` (SetTimezone, SetNudges, SnoozeNudges, RecordNudgeSent, EraseJournal) and `pomodoro.py` (SetPomodoro, StartFocus, StopTimer, FinishTimer).
  - `driving/queries/`: `journaling.py` (GetEntryReceipt, GetEntry, GetLogPrompt, GetDay; a task is a `TaskView`), `review.py` (GetProgress, GetWeek, ExportJournal), `settings.py` (GetSettings, ListDueNudges) and `pomodoro.py` (GetTimer, ListDueTimers; a timer is a `TimerView`), with their read models.
  - `driven/`: write side `EntryRepository`, `TaskRepository`, `ProfileRepository`, `AchievementRepository`, `PomodoroRepository`; read side `JournalReader`; `ChatPlatform` (Discord's channels, and whether a member can see one); `Clock`.
- `use_cases/`: one folder per use case, split like the driving ports. `access.py` holds the channel checks every command shares, and `recording.py` (`EntryRecorder`) what `LogEntry`, `StartTask` and `EndTask` share: the XP an entry earns, and the badges it unlocks once saved. `timers.py` (`TimerKeeper`) is what the commands that start or stop a timer share. `progress.py` holds helpers only queries use (a member's "today", their level and streak).

## Commands and Queries (CQRS)

| | Commands | Queries |
|---|---|---|
| Driving ports | `ports/driving/commands/` | `ports/driving/queries/` |
| Driven ports | `EntryRepository`, `TaskRepository`, `ProfileRepository`, `AchievementRepository`, `PomodoroRepository` | `JournalReader` |
| Adapter | `adapters/driven/sqlalchemy/`: SQLAlchemy ORM, async | `adapters/driven/sqlite/`: plain SQL with aiosqlite |
| Works with | domain entities (`Entry`, `Task`, `Profile`, `Timer`) | read models (frozen dataclasses defined with the query ports) |

- **Commands** change the database through the write side and return at most an ID: `LogEntry`, `StartTask` and `EndTask` return the new entry's ID, `StartFocus` the timer's, `FinishTimer` the ID of the break it started (if any), and the others nothing. The UI then asks a query for what it shows: after each of them, `GetEntryReceipt` draws the receipt.
- **Queries** never change anything. They read through `JournalReader` (and ask Discord, for nudges), and return read models. The read side's connection is opened with `PRAGMA query_only`, so SQLite itself refuses a write from it.
- Commands never use `JournalReader` or the queries' helpers, and queries never use the write side's ports. `tests/test_architecture.py` checks both.
- Both sides use **one database**, with no events and no bus: the read side's SQL reads the tables the write side keeps, and the `DiscordUseCases` container plays the part of a bus.
- **The write side owns the schema.** The tables are the SQLAlchemy models in `adapters/driven/sqlalchemy/models.py`; `Database.open` creates any that are missing at start-up, and refuses a database whose tables lack the models' columns (`OutdatedDatabase`): there are no migrations. The read side's SQL in `adapters/driven/sqlite/journal_reader.py` must follow them; `tests/test_sqlite_journal_reader.py` runs it against tables the write side created.

## Rules that live in the core

- The bot works only in the channels of `JOURNAL_CHANNEL_IDS`, and a member logs only where they can see the channel. Every command that names a channel checks both with Discord (`access.py`). A button alone proves nothing.
- A member works on one task at a time. Moments, breaks and drifts are logged in the running task, and refused with none (`NoTaskRunning`); a task's start and end are entries in it; wrap-ups and reflections belong to no task. Starting a task while another runs is a switch: the start form names the running task, and `StartTask` ends it, then starts the new one, both logged at the same moment (`domain/task.py`, `is_switch`), so the receipt counts the switch as one action and Undo takes it all back. A form whose task has since been replaced is refused (`TaskAlreadyRunning`), and so is an end for a task that is no longer running.
- An entry needs text if it is a note, a wrap-up or a reflection; the text, next step and task title have length limits.
- An entry is stamped with the time from the `Clock`, and with the member's calendar day and UTC offset at that moment, so changing their timezone later doesn't move it.
- XP, bonuses and badges are decided when the entry is logged (`LogEntry`, `StartTask`, `EndTask`), and stored with it. A badge is unlocked once (the primary key of `achievements`), and kept if its entry is undone.
- Members delete only their own entries; someone else's entry is "not found". Undoing a task's start removes the task only while nothing else is logged in it (and a switch's start makes the task it ended run again), and undoing its end reopens it only while no other task runs (`CannotUndoTask`).
- A nudge is due only within the member's hours, an interval (stretched by back-off) after their last entry or nudge, outside a snooze, in a journal channel they can still see, and while no pomodoro timer runs.
- A pomodoro timer belongs to a task, and a member has one at most (the unique index on running timers). Ending or switching the task stops it, and so does a break during a focus (`timers.py`). A timer closed after its end is closed at its end, so "ran its full length" is `closed_at = ends_at`. When a focus runs out, `FinishTimer` starts its break from the moment it ended; the next focus waits for the member. The first moment or end after a completed focus earns a bonus.

## Driven Adapters

- Discord adapter (`adapters/driven/discord/`): implements `ChatPlatform` with discord.py (a member's view of a channel, from the member cache or `fetch_member`). It is kept apart from the event handlers in `adapters/driving/discord/`, even though both use discord.py.
- SQLAlchemy adapter (`adapters/driven/sqlalchemy/`): the write side. `database.py` opens the async engine (SQLite through aiosqlite, with foreign keys and write-ahead logging on), `models.py` is the schema, and one module per write port.
- SQLite adapter (`adapters/driven/sqlite/`): the read side, plain SQL with aiosqlite.
- System adapter (`adapters/driven/system/`): the `Clock`, in UTC.

To move to Postgres: point the SQLAlchemy engine at Postgres, and add a read-side adapter with the same SQL. The core does not change.

## Composition Root

`main.py` reads `.env` (or `.env.<profile>`), opens the database (write side first, because it creates the tables), builds the adapters, passes them to the use cases (`build_use_cases`), and runs the Discord client. It is the only file that knows which adapters are in use. `scripts/seed_demo.py` is a second, small composition root for the dev profile.

## Data Ownership

Discord owns servers, channels, members, roles and permissions; the bot asks Discord each time instead of keeping a copy. The database stores only what Discord does not know:

- each member's profile: their timezone and nudge settings, and their pomodoro settings;
- their tasks: the title, where (channel and server), when it started and ended;
- their entries, each in its task (except wrap-ups and reflections): kind, text, next step, feeling, when (UTC, with their day and offset), where (channel and server), XP and bonuses;
- the badges they unlocked, when, and with which entry;
- their pomodoro timers, each in its task: focus or break, which of the round, when it started, was due to end and closed, and the channel it rings in.

Members can delete any entry (with the rules above for a task's start and end), and erase everything about them.

## Folder Layout

```
bot/
  core/
    domain/            # task.py, entry.py, rewards.py, streaks.py, achievements.py, nudges.py, pomodoro.py, timezones.py, profile.py, errors.py
    ports/
      driving/
        commands/      # journaling.py, tasks.py, settings.py, pomodoro.py
        queries/       # journaling.py, review.py, settings.py, pomodoro.py (with the read models)
      driven/          # write side, read side, ChatPlatform, Clock
    use_cases/         # access.py (shared checks), recording.py (commands' XP and badges), timers.py (commands' timers), progress.py (queries' helpers)
      commands/        # one folder per command
      queries/         # one folder per query
  adapters/
    driving/
      discord/         # client.py, use_cases.py (DiscordUseCases)
        ui/            # journal.py, review.py, settings.py, nudges.py, pomodoro.py, home.py, channel_card.py, hints.py, messages.py, theme.py
    driven/
      discord/         # ChatPlatform implementation
      sqlalchemy/      # write side: database.py, models.py (schema), repositories
      sqlite/          # read side: journal_reader.py (plain SQL)
      system/          # clock.py
main.py                # composition root
scripts/seed_demo.py   # a demo week for the dev profile
```

## Database

SQLite. Postgres later, as above.
