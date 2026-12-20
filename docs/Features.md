# Features of the bot

## The request

1. Create a Discord interstitial journaling bot.
2. Research interstitial journaling in depth, including the videos about it (see [Research](Research.md)).
3. Make it easy and pleasurable to use, so that members get hooked on it, and make it very engaging.
4. Make it ADHD friendly.
5. Store the data in SQLite.
6. Work only in the channels listed in the `.env` file.
7. Follow the architecture of the knowledge bot (hexagonal, CQRS), with SQLAlchemy for the write side and plain SQL for the read side.

## The idea in one paragraph

Interstitial journaling means writing a few lines every time you switch tasks: what you just did, how you feel, and the very first step of what's next, each entry with its time. The bot makes that take seconds inside Discord. It asks for the task first, and every log is recorded under the task it was written in; when a task ends, the bot asks whether to start another. Every entry answers with a private **receipt** that makes time visible ("42 min since your last entry") and rewards the habit (XP, levels, a forgiving streak, badges). Members who want it get a visual **pomodoro timer** inside their task: a focus, a break, a ping at each switch, and the journal asks what each focus got done. The journal is private: only its author sees it, unless they share an entry.

## How each feature is built

### 1. Tasks

- **Every log belongs to a task.** A task is what the member is working on now, and the parent of every moment, break and drift logged while it runs. Its start and its end are entries too, so the day reads: started, the moments, done.
- **`/show`** shows the journal's first screen, for the member alone: the card's text and its eight buttons, opening with where they are:
  - the task they're on and for how long: "You're on **Write the report** · 25 min in";
  - if the latest thing they logged in it was a break or a drift, that too: "On a break · 12 min so far", or "You drifted 3 min ago", pointing to **Log a moment** for when they're back;
  - its pomodoro timer, if one runs: "🍅 **Focus 2 of 4** · ends 10:25 (in 14 minutes)";
  - the task's moments, breaks and drifts so far, zeros included, and its completed focuses once there are some: "So far: 📝 2 moments · ☕ 1 break · 🌀 0 drifts · 🍅 1 focus";
  - or "Ready when you are" when no task runs.
- **Start a task** (on the card or that screen) opens a form:
  1. **What's the task?** (1 to 200 characters, one line). The form offers what the member said was next when they last ended a task or wrapped up the day.
  2. **Or pick a recent task**: a menu of their last 20 tasks, each name once, newest first, so a task they do often takes a tap instead of typing. Picking one replaces what's typed in the box. A switch doesn't offer the task it ends. With no tasks yet, the menu isn't shown, and the box is needed.
  3. **Tiny first step** (optional, up to 200 characters, one line): "Starting is the hard part: make it so small it's almost silly."
  4. **How do you feel?** (optional).
  5. **🍅 Focus with a pomodoro timer**, ticked, only when the member turned the timer on (feature 10). Untick it to skip the timer this time.
- **One task at a time, and starting always asks the name.** **Start a task** during a task opens the same form, titled "Switch to a new task", which says what it ends: "Starting it ends Write the report, 47 min in." Sending it ends the running task (with an empty end, as if **End task** were sent blank) and starts the new one, at the same moment.
- **A switch is one step.** Its receipt says which task ended and how long it took, in place of the time since the last entry, and its XP and badges include the end's ("+25 XP (Task done +15)"). **Undo** on it takes back the whole switch: the new task goes, and the old one runs again.
- If another task started after the form opened (in another window, say), sending the form leaves that task running and says so, with **Start a task** and **End task**.
- **The bot asks for the task first.** With no task running:
  - **Log a moment** and **I drifted** open the start form, titled "First, what's your task?".
  - **Break** says the pause is the member's own, so there is nothing to log, and offers **Start a task**.
  - `/log`, `/break` and `/drift` without text do the same as their buttons. With text, they say no task is running, with a **Start a task** button.
- **End task** (on the card, on a receipt, or `/end`) opens a form titled with the task ("Done: Write the report"), which says how long the member has been on it. Its three boxes are **What got done?**, **What's next?** and the feeling, all optional. **`/end done:Drafted the intro next_step:Reply to Sam`** ends it at once.
- **Then the bot asks: "Start another task?"** The end's receipt names the task, how long it took and what was logged in it (moments, breaks, drifts). It has two buttons:
  - **Start another task** opens the start form, which offers what's next as the task.
  - **Not now** answers "No rush. **Start a task** is on the journal card whenever you're ready."
- **Tasks never end by themselves.** One left running at night is still running in the morning, and the day view shows it as started earlier.
- **A wrap-up and a reflection belong to no task:** they look back over a day or a week.

### 2. Logging a moment

- Each journal channel has a **card** from the bot, kept as the channel's newest message: "What are you working on?", with eight buttons in three rows: **Start a task** and **End task**; **Log a moment**, **Break** and **I drifted**; **My day**, **Progress** and **Settings**.
- **Log a moment** (during a task) opens a small form with three boxes. Only the first is needed:
  1. **What did you just do?** (1 to 1000 characters, line breaks allowed)
  2. **What's next? Your tiny first step** (optional, up to 200 characters, one line): "So small it's almost silly: open the doc."
  3. **How do you feel?** (optional): five radio buttons, from 🤩 Great to 😩 Drained, all in view, one tap. Every form that asks how they feel (start, end, moment, wrap-up) uses them. Discord allows no ordinary buttons in a form; radio buttons are its one-tap choice.
- **The form picks up where you left off.** Its title and hints change:
  - "First check-in today".
  - "Welcome back from your break", with how long it lasted.
  - Otherwise, the task and how long the member has been on it: "On Write the report · 25 min in."

  The first box shows the step planned last time: "You planned: open the slides".
- **`/log`** opens the same form. **`/log did:Sent the invoice next_step:open the pricing email`** logs at once, without the form.
- Every reply is **ephemeral**: only the member sees it.

### 3. Break and Drift

- **Break** (or `/break`) logs a break in one tap, no typing. The receipt has an **I'm back** button, and the next entry says how long the break lasted.
- **I drifted** (or `/drift`) is for when the member notices they got distracted. Noticing is coming back, so it opens a short form titled "🎯 I'm back on track": **What pulled you away?**, a menu of 16 common distractions (phone, messages, email, social media, videos, news, games, shopping, a rabbit hole online, another task, someone interrupting, noise, a stray thought or worry, hunger or thirst, tiredness, feeling stuck or overwhelmed) of which they can pick up to three; **In your own words**, for what the menu doesn't say; and **Your tiny step back** (the one they planned shows in it). All three are optional, and so is how they feel. The drift's text is the picks, then their words: "Phone, videos or TV: one message, then 20 min". Sending it logs the drift; its receipt says "Drift caught: back on track!". Discord names a form's button **Submit** and doesn't let bots rename it, so the title carries "I'm back on track". Noticing is the skill, so a drift earns more XP than a break and has its own badge.
- Both take an optional note when used as commands: `/break note:walk`, `/drift note:email`. With a note, they log at once, without the form.
- Both are logged in the running task (see feature 1 for what happens with none).

### 4. The receipt

After every entry the member sees a private card with:

- the time of the entry and **the time since the last one**: "42 min since your last entry", "Your break lasted 18 min", "First entry of the day", or "Welcome back! It's been 4 days, and one line is all it takes. No catching up needed.";
- **its task**: the task's name on a start (and after a switch, the task it ended: "Done: Write the report · 47 min"); on an end, how long it took and what was logged in it; otherwise how far in ("Write the report · 1h in");
- what they wrote, the next step ("That's your only job now."), and the feeling;
- **the XP it earned**, with each bonus named, their **level** with a progress bar, and **the streak** with the day's count;
- **LEVEL UP!** and **Badge unlocked!** when they happen, in gold;
- on the first entry ever, three lines on how the method works; until the timezone is set, a hint to set it;
- a short, varied encouragement in the footer;
- a first row of what to do next:
  - after a start: **Log a moment**, **Break**, **I drifted** and **End task**;
  - after a break: **I'm back** and **End task**;
  - after a moment (from **Log a moment** or **I'm back**) or a drift: **Log a moment**, **Break**, **I drifted** and **End task**;
  - after an end: **Start another task** and **Not now**;
- then **My day**, **Share** (if the entry has text, or is a task's start or end), **Undo**, and **Set timezone** until it is set.

**Undo** deletes the entry (a mis-tap shouldn't stay):

- Undoing a task's start also removes the task, but only while nothing else has been logged in it; otherwise the bot says to end the task instead. Undoing a switch's start also makes the task it ended run again.
- Undoing a task's end reopens the task, unless another task has started since.

**Share** posts the entry in the channel for everyone, with the member's name: some people work better in company (body doubling). A start is shared as "Starting: **Write the report**", an end as "Done: **Write the report**". Sharing is per entry, and only by the author.

### 5. My day

**My day** (or `/today`) shows the day as a timeline:

- **Each line** has the entry's time (in each viewer's own clock), its kind and text, the next step, and the gap since the entry before. Gaps of 90 minutes or more get an hourglass.
- **Tasks:**
  - Each task's start shows its name in bold.
  - The logs inside a task are indented under it.
  - Its end says how long it took: "Done (1h 5m): Drafted the intro".
  - A task carried over from an earlier day gets a heading, "*(started earlier)*".
- **"At a glance"** counts the entries, tasks done, breaks and drifts, the span of the day and the moods. A task still running today is shown as **On it now**.
- **Buttons:** **Log a moment** and **End task** while a task runs, **Start a task** otherwise, and **Wrap up my day** on today.
- **◀** and **▶** browse earlier days (not past today).
- **A long day** keeps the newest entries and says how many earlier lines `/export` has.

### 6. Wrapping up the day

**Wrap up my day** (on the day view, or `/wrap`) asks "How did today go?" (wins count, even tiny ones), **tomorrow's very first step** ("Decide it now, and tomorrow starts itself"), and the feeling. Tomorrow's first form then shows that step.

### 7. The weekly review

`/week` shows the last 7 days as bars, with each day's average mood, and the patterns, stated as observations, never grades: how many entries and tasks done, the hour they log most, the typical gap between entries (nights don't count), drifts caught, next steps planned, breaks taken (and a gentle note if 10 or more entries and no breaks). A long typical gap suggests nudges. **Reflect (2 min)** opens Plus, Minus, Next: what went well (needed), what didn't, and one thing to try next week. The reflection is saved as an entry.

### 8. XP, levels, streaks and badges

| Entry | XP | Bonus | XP |
|---|---|---|---|
| Task started | 10 | Next step (or first step) written | +5 |
| Moment | 10 | Feeling picked | +3 |
| Break | 4 | First entry of the day | +10 |
| Drift | 6 | Back after 3 or more days away | +20 |
| Task ended | 15 | A moment or a task's end after a completed pomodoro focus | +5 |
| Wrap-up | 20 | | |
| Reflection | 30 | | |

- The same kind of entry again within 60 seconds earns 1 XP, so mashing a button doesn't pay, while a break followed at once by "I'm back" earns its full XP. Ending a task within 60 seconds of starting it earns 1 XP too.
- A task's start and end count as entries for the badges and the streak, and a first step counts as a next step.
- **The focus bonus** goes to the first moment or end logged after a pomodoro focus ran its full length (or its time is up): the receipt says "🍅 after a focus +5". A focus stopped early earns none, and neither does a moment logged during a focus.
- **Levels**: level 1 needs 100 XP, and each level 50 more than the one before. Fifteen titles, from Fresh Page 📄 through Time Spotter ⏱️ and Galaxy Brain 🌌 to Legend of the Gaps 👑; past 15, the last title is numbered.
- **The streak** counts the days with at least one entry, in the member's own calendar. **One missed day never breaks it**; two missed days in a row end it. When yesterday was missed, the bot says so kindly: "log today and the streak lives on". The best streak is kept.
- **19 badges**, each with XP: First Page, First Step, Day Closer (first wrap-up), Mirror, Mirror (first reflection), Getting the Hang (10 entries), Habit Builder (50), Centurion (100), Chronicler (500), Step Master (25 next steps), Warming Up (3-day streak), One Week Wonder (7), Monthly Momentum (30), Unstoppable (100), Full Spectrum (8 entries in a day), Full Circle (a wrap-up after 4 or more entries that day), Early Bird (an entry from 4 to 7 AM), Night Owl (11 PM to 4 AM), Drift Catcher (10 drifts) and Comeback Kid (back after 3 or more days).
- **`/progress`** shows the level and XP to the next, the streak, all-time counts (tasks done among them), **Almost there**: the three badges they are closest to ("Getting the Hang: 2 more"), and the badges unlocked; the rest stay a mystery ("12 more to discover").
- A badge is never taken away, even if the entry that unlocked it is undone.

### 9. Gentle nudges

Off by default. In **Settings > Nudges**, a member picks how often (every 15, 30, 45, 60, 90, 120 or 180 minutes, or off) and the hours (from, until, on their own clock; past midnight works, and from = until means all day). Then:

- A nudge comes once a full interval has passed since their last entry or last nudge, only within their hours, and not while snoozed. The first one comes an interval after turning them on.
- It is posted **in the journal channel where they turned nudges on**, because the bot works only in the journal channels. It mentions only them (so Discord notifies them), says nothing about their journal, and deletes itself after 20 minutes. Its buttons, **Log a moment**, **On a break** and **Snooze 1h**, work only for that member, and remove the nudge once used.
- **Unanswered nudges back off**: after one goes unanswered the wait doubles, after two it triples, and stays there until they log again. Logging anything resets it.
- **Pause 2h** on the settings card snoozes them too.
- A nudge is skipped if the member can no longer see the channel, or if the channel was taken out of `JOURNAL_CHANNEL_IDS`, and **while their pomodoro timer runs**: they are focusing or resting, and the timer pings them itself.

### 10. The pomodoro timer

A visual timer for working in short sprints: a focus (25 minutes by default), then a short break, and a long break after every fourth focus. It lives inside the journal, so every switch it makes is a moment the journal can catch.

- **It is a choice.** Off by default. **Settings › 🍅 Pomodoro** turns it on, with radio buttons for the lengths: focus 15, 20, 25, 30, 45 or 50 minutes; short break 3, 5 or 10; long break 10, 15, 20 or 30. When it is on, the start form has **🍅 Focus with a pomodoro timer**, ticked, so each task can have it or not. **`/focus`** starts one any time (with the member's lengths, or the classic 25/5/15 if they never set them); with no task running, it opens the start form with the box ticked.
- **A timer belongs to a task**, and one runs at a time. Ending the task, switching to another, or tapping **Break** stops a focus (a break the member takes is a break). A moment or a drift leaves it running: noting a stray thought is how a focus survives it.
- **The timer card** is private: the phase ("🍅 Focus 2 of 4", "☕ Short break", "🌴 Long break"), the task, a progress bar (`▰▰▰▰▱▱▱▱▱▱` **10 of 25 min**), the time left and the end time, which Discord counts down by itself, and the round in tomatoes: 🍅 for each focus done, 🌱 for the one growing, ⚪ for those to come. A tip in the footer ("Phone face down?", "Stand up, stretch"). Its buttons: **Refresh** and **Stop timer** (during a break, also **Skip break: focus 3**), then **Log a moment**, **I drifted** (during a focus) and **End task**. The bot redraws the card as the timer runs for as long as Discord allows (15 minutes after the click that showed it); **Refresh** redraws it any time.
- **Receipts show it.** During a task, a receipt says "🍅 **Focus 1 of 4** · ends 10:25 (in 25 minutes)" and has a **Timer** button; with the timer on and none running, a **Focus** button starts one.
- **When a focus ends**, its break starts on its own, from the moment the focus ended, and the bot pings the member **in the channel where the timer started**: "🍅 **Focus 2 done!** You've earned a break, until 10:30. What did it get done? One line keeps the thread." **Log a moment** opens the log form titled "🍅 Focus 2 done!", for a bonus (feature 8). **End task** is there too.
- **When a break ends**, the ping says "☕ **Break's over!** Ready for focus 3?", with **Start focus 3**. **The next focus never starts on its own**: a tap, never a surprise.
- Like a nudge, a ping mentions only the member, never names the task (the journal is private), works only for them, deletes itself once answered or after 30 minutes, and goes only where they can still see the channel. A timer found more than 10 minutes after it ended (the bot was offline) closes quietly: no ping, and no break after it.
- **Focuses count.** A focus that ran its full length counts on its task (the end's receipt, a switch's receipt, `/show`), in `/progress` ("🍅 12 focuses") and in the export ("Done (1h 05m), 🍅 2 focuses"). A focus stopped early counts nowhere, and the card says so kindly: "It ran 12 min, and every minute of focus counts."

### 11. Settings, export and erase

`/settings` (or **Settings** on the card) shows:

- **Timezone**: not set means UTC. Members type it the way they say it: a city (`Kolkata`, `New York`), an abbreviation (`PST`, `IST`), an IANA name (`Asia/Kolkata`) or an offset (`UTC+5:30`). The card shows the time it gives, to check. Each entry keeps the calendar day and offset it was logged with, so changing the timezone later doesn't move old entries.
- **Gentle nudges**: as above.
- **Pomodoro timer**: on or off, and its lengths, as above.
- **Export** (or `/export`): the whole journal as a Markdown file, one section per day, at the member's clock times, each task's logs nested under its start, and each end with its completed focuses.
- **Erase...**: asks first, offering Export; then deletes every task, entry, badge, timer and setting the bot keeps about the member.

### 12. Channels

- The bot works **only in the journal channels**, the text channels listed in `.env` (`JOURNAL_CHANNEL_IDS`). Every command and button checks it first; elsewhere it answers, privately, with the list of journal channels. A thread counts as its channel. The channels can be in several servers.
- **Each member has one journal**, whichever journal channel they log in. An entry remembers its channel and server.
- A member must be able to see a journal channel to log there. The core checks this with Discord on every entry, so an old button stops working for a member who lost access.

### 13. When members write in the channel

The bot can't make ordinary messages private, so when a member writes in a journal channel it replies, once a day per member and channel: "psst: messages here are public. To keep it in your private journal, tap Log a moment, or use /log." The reply doesn't ping and deletes itself after 2 minutes. Once nobody has posted for 10 seconds, the card moves back below the new messages.

## Made for ADHD

| ADHD challenge | What the bot does |
|---|---|
| Starting is hard | One button on the newest message; starting a task needs only its name, offered from what they said was next; the first step is "so small it's almost silly". |
| Losing the thread | One task at a time, named on every receipt and form ("On Write the report · 25 min in"); ending it asks "Start another task?", so there's always a next thing, or a kind "No rush". |
| Time blindness | Every receipt says how long since the last entry; breaks are timed; the day view shows the gaps; the week finds the typical gap; an optional pomodoro timer makes the time left visible, as a bar and tomatoes. |
| Working memory | The form reminds you of the step you planned, and how long your break lasted. |
| Distraction | "I drifted" opens "I'm back on track": noticing is coming back, and a win (more XP than a break, a badge). What pulled them away and the step back are optional. |
| Shame and all-or-nothing thinking | Streaks forgive a missed day; coming back earns a bonus and a badge; empty days say "and that's completely okay"; patterns are observations, never grades; no leaderboards. |
| Few choices up front | Start and End on top, three logging buttons below; everything else is one row below, or one tap away. |
| Novelty and dopamine | Immediate XP, varied encouragements, level titles, surprise badges, "Almost there" goals. |
| Remembering to do it | Optional nudges, within chosen hours, that back off when ignored and snooze; the pomodoro timer pings at each switch and asks what the focus got done. |
| Hyperfocus and forgotten breaks | The pomodoro break starts on its own when a focus ends; the next focus waits for a tap. |
| Overwhelm | Short limits (a line is plenty), one card at a time, every reply private. |

## Choices made without asking (please confirm)

The request left these open. Each has a default; tell us if you want another.

- **Private by default.** Every entry, receipt and view is visible only to its author. A member shares an entry with **Share**. Alternative: public by default, or a channel setting.
- **The card in each channel** is the way in: Discord tells bots nothing when someone opens a channel, and can show a private message only in reply to a click or a command. So the card is public (the same for everyone), and kept as the newest message.
- **One journal per member** across all journal channels and servers. Alternative: a separate journal per channel or per server.
- **Nudges are posted in the journal channel** (as you asked, the bot works only in the listed channels), mentioning the member, with no content from their journal, and deleted after 20 minutes. Alternative: direct messages, which are more private but outside the listed channels.
- **Nudges are off by default** and opt-in, with back-off and snooze, so they can't nag.
- **The streak forgives one missed day**; two in a row end it. Alternatives: a strict daily streak, or "freeze" tokens earned by logging.
- **Days follow UTC until the member sets a timezone.** Discord doesn't tell bots a member's timezone. The receipt asks them to set it until they do.
- **Members can Undo any entry and Erase everything.** Badges already earned are kept when an entry is undone.
- **No leaderboards or public stats**, so nobody is compared or shamed. Alternative: an opt-in server leaderboard of streaks.
- **XP and badge values, level curve and titles** are as in feature 8: early levels come fast (a first entry with a next step and a feeling, plus the two badges it unlocks, earns 78 of the first 100 XP).
- **Text limits**: 1000 characters for what you did, 200 for the next step. Short on purpose: a line is plenty.
- **Weekly review is on demand** (`/week`), not posted automatically. Alternative: a weekly nudge to reflect.
- **No REST API.** The knowledge bot has one; this request didn't ask for one, so the bot has none (see the open questions).
- **The privacy hint** replies at most once a day per member per channel, deleted after 2 minutes.
- **The Server Members intent** is required, to check quickly that a member can see a journal channel.

On tasks:

- **One task at a time; starting another switches.** Start a task during a task asks the new task's name, then ends the running one (with an empty end) and starts the new one. Alternatives: ask "End this task first?" before the form, or tasks that run side by side, with a choice of task on each log.
- **Moments, breaks and drifts need a running task**; with none, Log a moment and I drifted ask for the task first. Alternative: an "untitled" task started on its own.
- **A break between tasks isn't logged.** Tapping Break with no task running says the pause is the member's own. Alternative: log it outside any task.
- **The drift form offers 16 common distractions**, up to three picks, saved as the drift's words (no new table), so renaming one later never changes old drifts. Alternatives: one pick only; a list members edit; counting the distractions in the week's patterns.
- **Wrap-ups and reflections belong to no task**, because they look back over a day or a week.
- **The end form is all optional**: a member can end a task in one tap and a send. Alternative: require what got done.
- **The start form offers the last "What's next?"** (from a task's end or a day's wrap-up) as the task's name.
- **The start form offers the last 20 tasks to pick from**, each name once, newest first, read from the tasks the bot already keeps. A pick wins over the typed box, which may hold only the offered "What's next?". Alternatives: more or fewer (a Discord menu holds at most 25), or a list of favourite tasks the member keeps.
- **Tasks never end by themselves**, even overnight. Alternative: end a task after some hours, or at the end of the day.
- **Undo** removes a task with its start only while nothing else was logged in it, and an end's undo reopens its task only if no other task is running. Undoing a switch's start reopens the task it ended.
- **XP for tasks**: 10 for a start and 15 for an end (1 if it ends within 60 seconds), with the usual bonuses.

On the pomodoro timer:

- **Off by default, and a choice per task.** Turned on, it is offered ticked on every start form; `/focus` works either way. Alternative: always on, or never offered on the form.
- **Lengths offered**: focus 15, 20, 25, 30, 45 or 50 minutes; short break 3, 5 or 10; long break 10, 15, 20 or 30, after every fourth focus. The defaults are the classic 25/5/15. Alternative: free typing of any length.
- **The round of four is counted per task**: a switch starts again at focus 1. Alternative: count focuses across tasks, through the day.
- **A break starts on its own; a focus never does.** Alternative: a continuous cycle, or nothing automatic.
- **Pings go to the channel where the timer started**, mentioning the member, never naming the task, deleted after 30 minutes. Alternative: direct messages.
- **Tapping Break stops a focus**; a moment or a drift doesn't. Alternative: pause the focus during a break and resume it after.
- **No nudges while a timer runs.**
- **A focus that ran its full length counts**, and the first moment or end after it earns +5 XP. Stopped focuses count nowhere. Alternative: XP for the focus itself, or a pomodoro badge (it would need the database reset, since the badges' list is fixed in the table).
- **The card redraws itself for 14 minutes** after each click (Discord lets a bot edit a private message for 15), then by its Refresh button. Alternative: a public timer message in the channel, editable without limit but seen by everyone.

## Open questions

- Should nudges come by direct message instead, or as well? They would be more private, but outside the journal channels.
- Should there be an opt-in leaderboard, or a weekly "who journaled" shout-out, for servers that want friendly accountability?
- Would you like an AI-written weekly summary of a member's entries? It would mean sending journal text to an AI service, so it should be opt-in.
- Should the bot offer a "parking lot" for stray thoughts and to-dos that come up while working, separate from entries?
- Should there be a REST API, like the knowledge bot's, for example to log from a phone shortcut or a watch?
- Should a server's admins be able to change the defaults (XP values, the hint, nudge limits) per server?
