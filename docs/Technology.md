# Technologies

## Language
Python 3.14 (pinned in .python-version)

## Package and environment manager
uv

## Libraries
- discord.py: receives events and interactions from Discord, and reads its channels and members
- SQLAlchemy (async ORM): the write side of the database
- aiosqlite: async access to SQLite, for SQLAlchemy and for the read side's plain SQL
- python-dotenv: loads the settings from the .env file
- tzdata: the timezone database, for members' timezones on systems without one (Windows)

## Testing
pytest. Tests call the use cases with `asyncio.run`; there is no pytest-asyncio.

## UI
Discord embeds, buttons, slash commands (/journal, /start, /end, /log, /break, /drift, /focus, /wrap, /today, /week, /progress, /settings, /export), pop-up forms (modals) with menus, radio buttons and a checkbox, and ephemeral cards (the pomodoro timer's card is edited as the timer runs)

## Database
SQLite, in write-ahead-logging mode. The write side (SQLAlchemy) owns the schema; the read side reads it with plain SQL. It can be replaced with Postgres later without changing the core (see Architecture.md).

## Configuration
A .env file holding the bot token, the IDs of the journal channels, and optionally the database path. `.env.example` lists the settings.

## Deployment
Ubuntu 20.04.6 LTS server, as a systemd service. Its system Python is 3.8, so Python 3.14 is installed through uv (`uv python install`), not apt.
