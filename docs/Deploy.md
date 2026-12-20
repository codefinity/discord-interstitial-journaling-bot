# Deploy on Ubuntu 20.04.6 LTS

This guide runs the bot on an Ubuntu 20.04.6 LTS server as a systemd service. The service starts the bot when the server boots, and restarts it if it crashes.

## Before you start

You need:

- The bot set up in Discord, with its token and the journal channels' IDs. See [Configure](Configure.md), steps 1 to 3.
- An Ubuntu 20.04.6 LTS server that you can reach over SSH with a user that can run `sudo`.

The bot only connects out to Discord, so it needs no open ports, no domain and no web server.

Ubuntu 20.04 comes with Python 3.8, but the bot needs Python 3.14. You will install Python 3.14 with uv, only for the bot's user. Don't install Python with `apt`, and don't change the system's Python.

Run only one copy of the bot with the same token. If the bot is running on your computer, stop it before you start it on the server.

## 1. Install the tools

Install curl and git:

```sh
sudo apt update
sudo apt install -y curl git
```

Install uv into `/usr/local/bin`, so that every user can run it:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
uv --version
```

## 2. Create a user for the bot

```sh
sudo adduser --system --group --home /opt/journalbot journalbot
```

The bot runs as the `journalbot` user, which can't log in. The user's home folder, `/opt/journalbot`, will hold the code, Python and the database.

## 3. Get the code

Open a shell as the bot's user. Run the rest of the commands in steps 3 to 6 in this shell:

```sh
sudo -u journalbot -H bash
cd ~
```

If the code is in a git repository that the server can reach, clone it:

```sh
git clone <repository-url> app
```

Otherwise, copy it from your computer:

1. On your computer, in the project folder, pack the code into an archive. Leave out your `.venv`, your `.env` and `.env.dev` files and your databases:

   ```sh
   tar --exclude=.git --exclude=.venv --exclude=.env --exclude=.env.dev --exclude="*.db*" --exclude=__pycache__ --exclude=.pytest_cache -czf ../journalbot.tar.gz .
   scp ../journalbot.tar.gz <you>@<server>:/tmp/
   ```

   These commands work in PowerShell on Windows 10 and later, as well as on macOS and Linux.

2. On the server, in the bot user's shell, unpack the archive:

   ```sh
   mkdir app
   tar -xzf /tmp/journalbot.tar.gz -C app
   ```

## 4. Install Python and the libraries

```sh
cd ~/app
uv python install
uv sync --frozen --no-dev
```

- `uv python install` reads `.python-version` and installs Python 3.14 under `/opt/journalbot`. It warns that `/opt/journalbot/.local/bin` is not on your PATH. You can ignore the warning, because the bot runs the Python in `.venv` directly.
- `uv sync` creates `.venv` and installs the exact library versions from `uv.lock`, without the test tools.

## 5. Create the .env file

```sh
cp .env.example .env
chmod 600 .env
nano .env
```

Fill in `DISCORD_TOKEN` and `JOURNAL_CHANNEL_IDS`, as described in [Configure](Configure.md#4-fill-in-the-env-file).

Also set `DATABASE_PATH=/opt/journalbot/journal.db`. This keeps the database outside the `app` folder, so it is safe when you replace the code.

## 6. Try the bot

```sh
.venv/bin/python main.py
```

When the bot logs `Serving journal channel '<name>' in '<server>'` for each journal channel, open one in Discord: the card with **Start a task** is its newest message. Click **Start a task**, name a task and send the form: the bot should answer with a receipt only you can see.

Press **Ctrl+C** to stop the bot, then type `exit` to leave the bot user's shell.

## 7. Run the bot as a service

Run this step as your own user, not in the bot user's shell: the bot's user can't use `sudo`. `whoami` should print your own username, not `journalbot`.

Create the service file:

```sh
sudo tee /etc/systemd/system/journalbot.service > /dev/null <<'EOF'
[Unit]
Description=Interstitial journaling Discord bot
Wants=network-online.target
After=network-online.target

[Service]
User=journalbot
Group=journalbot
WorkingDirectory=/opt/journalbot/app
ExecStart=/opt/journalbot/app/.venv/bin/python main.py
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=full
ProtectHome=yes

[Install]
WantedBy=multi-user.target
EOF
```

Start the service, and set it to start at boot:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now journalbot
systemctl status journalbot
```

The status should say `active (running)`.

## Everyday tasks

### Read the logs

```sh
journalctl -u journalbot -f          # follow new lines; Ctrl+C to stop
journalctl -u journalbot -b          # everything since the server booted
```

### Restart or stop the bot

Restart the bot after you change `.env`:

```sh
sudo systemctl restart journalbot
sudo systemctl stop journalbot
```

While the bot is stopped, the buttons and commands don't answer, and no nudges or timer rings are sent. A timer that ran out more than 10 minutes before the bot started again closes without ringing. Members' journals are safe in the database; when the bot starts again, every button works again, even on old messages.

### Update the bot

Open a shell as the bot's user, and get the new code:

```sh
sudo -u journalbot -H bash
cd ~/app
git pull
```

If you copied the code instead, unpack the new archive over the old files with `tar -xzf /tmp/journalbot.tar.gz -C ~/app`.

Then, still in the bot user's shell, install any new libraries, leave the shell and restart the service:

```sh
uv sync --frozen --no-dev
exit
sudo systemctl restart journalbot
```

The bot doesn't migrate its database. A new version that only adds tables (as the pomodoro timer did) needs nothing: the bot creates them when it starts, and members keep their journals. If a new version changes existing tables (as tasks did), it refuses to start with the old database and logs `The database ... was made by an older version of the bot`. Then back up the database (below), stop the service, move `/opt/journalbot/journal.db` and the `journal.db-wal` and `journal.db-shm` files beside it away, and start the service: it creates a new, empty database, and members start new journals.

### Back up the database

Members' journals are personal, so back them up and keep the copies private. `sqlite3` can copy the database safely while the bot is running:

```sh
sudo apt install -y sqlite3
sudo -u journalbot sqlite3 /opt/journalbot/journal.db ".backup '/opt/journalbot/journal-backup.db'"
```

Copy `journal-backup.db` somewhere safe off the server. Don't copy `journal.db` by itself while the bot runs: recent changes may still be in `journal.db-wal`.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `systemctl status` shows the service restarting again and again | The bot stops at start-up when a setting is wrong. Find the reason with `journalctl -u journalbot -n 50`, then see [Check the settings](Configure.md#5-check-the-settings). |
| `systemctl status` shows `status=200/CHDIR` | The service can't enter its `WorkingDirectory`. The code must be in `/opt/journalbot/app`, as in step 3: the service file's `ProtectHome=yes` hides `/home` from the service. |
| `systemctl status` shows `status=203/EXEC` | The service can't run `.venv/bin/python`. Usually `uv python install` and `uv sync` were run as another user. Delete `.venv` and repeat step 4 in the bot user's shell. |
| The log says `Turn on the Server Members Intent` | Turn it on in the Developer Portal (Configure, step 1.5), then restart the service. |
| The log says `Journal channel <ID> in JOURNAL_CHANNEL_IDS ...` | The rest of the message says what is wrong with that ID: not a channel the bot can see (wrong ID, or the bot isn't in that server; it lists the servers it is in), a server's ID, or not a text channel. See [Check the settings](Configure.md#5-check-the-settings). |
| The slash commands don't appear in Discord | The bot was invited without the `applications.commands` scope. Open the invite link from Configure, step 2, again. Then restart your Discord app. |
| No card in a journal channel | The log shows `Can't keep the journal card ...` with the permissions to allow for the bot in that channel (see [Configure](Configure.md#2-invite-the-bot-to-your-server)). Restart the bot after allowing them. |
| A member's nudges don't arrive | The log shows `Could not nudge member ...` if the bot can't post in the channel. Nudges also stop while the member is snoozed, outside their hours, or if they can no longer see that channel. |
| The log says `The database ... was made by an older version of the bot` | The new version changed the tables. See [Update the bot](#update-the-bot). |
| Members' days roll over at the wrong time | Their timezone isn't set: days follow UTC until they set it in `/settings`. |
| `sudo` asks for the password for `journalbot` | You are still in the bot user's shell. Type `exit`, and run the command again as your own user. |
| `uv: command not found` | uv isn't in `/usr/local/bin`. Repeat step 1. |
