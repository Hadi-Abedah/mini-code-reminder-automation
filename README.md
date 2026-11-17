# mini-code-reminder-automation

## Project layout

- `main.py`: command-line entry point.
- `whatsapp.py`: message formatting and the Python-to-Node bridge.
- `dashboard/`: Python package containing authentication, the browser client,
  lesson helpers, and HTML selectors.
- `node_sender/`: JavaScript sender, connection handling, send history logic,
  and JavaScript tests.
- `tests/`: Python tests.

Run commands from the project root. `package.json`, `package-lock.json`, and
`requirements.txt` stay here, alongside `.env` and `groups.json`. WhatsApp
sessions and send history remain in `.whatsapp/`.

## Scheduled class links

Preview today's future jobs without saving jobs or sending messages:

```bash
.venv/bin/python -m scheduling.discovery
```

Run the persistent scheduler from the project root:

```bash
.venv/bin/python -m scheduling.scheduler
```

It uses UTC and creates `data/scheduler.sqlite` on startup, relative to the
project directory. The database is ignored by Git. Run only one scheduler
process against this file. Press Ctrl+C to stop it. Starting the scheduler enables
automatic link sending. It discovers today's active lessons at startup and at
midnight in `LESSON_TIMEZONE` (default `Asia/Damascus`). It maps lesson names using
`groups.json`, converts source times to UTC, and registers one-time jobs two
minutes before class. The OS timezone and Dutch message-display timezone do not
affect these firing times.

Unmapped lessons and firing times already in the past are skipped. Repeated
discovery replaces matching jobs and removes obsolete lesson jobs after a
successful scrape and parse. Changes during the day are picked up on the next
discovery, including a scheduler restart. Discovery itself stays in memory;
only the lesson jobs and their group-ID arguments are persisted. Missed link
jobs have a one-second grace period, so an outage does not trigger a backlog of
late links. Discovery failures are logged; there are no automatic discovery
retries before the next daily run or restart. Lessons just after midnight whose
reminder time falls on the previous day are outside this today-only workflow.

`scheduling.jobs.send_lesson_link(group_id)` loads dashboard credentials
from the project's `.env`, authenticates headlessly, reads the current banner
URL, closes the browser, and sends the URL alone to the supplied WhatsApp group.
A missing URL or browser timeout fails the job without sending; no retries are
configured yet.

## Setup

Run these commands from this directory:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PLAYWRIGHT_BROWSERS_PATH=0 .venv/bin/python -m playwright install chromium
```

Browser binaries are installed alongside Playwright inside `.venv`, instead of
the shared user cache. The client defaults to this location at runtime.
Repeat the browser install command after upgrading Playwright.

Copy `.env.example` to `.env` and fill in your credentials, then run:

```bash
.venv/bin/python main.py
```


## WhatsApp reminders with Baileys

The Python scraper sends structured lesson data to a Node.js Baileys process.
Each exact lesson name maps to one WhatsApp group. The default command still
only prints lessons. Dashboard dates and times are interpreted in the source
IANA timezone configured in `.env` (default: `Asia/Damascus`):

```dotenv
LESSON_TIMEZONE=Asia/Damascus
```

Set this to the timezone your dashboard uses, such as `Africa/Cairo`, for another
user. Today's dashboard date is also selected in that zone. WhatsApp messages
convert the lesson date and time to `Europe/Amsterdam`, labeled `Dutch time`.
Daylight saving is handled automatically for the lesson's date, including a
changed calendar date after conversion. Both `7pm` and `5:30pm` are supported.
The cron schedule still uses the Raspberry Pi's system timezone.

Node.js 22.23.3 and its bundled npm are installed locally in `.venv/node` on this
computer. From the project root, make them available in your terminal:

```bash
export PATH="$PWD/.venv/node/bin:$PATH"
node --version
npm ci
```

For another computer, install Node.js 22 or newer and npm first. Python finds the
local runtime automatically, or uses `NODE_BINARY` / `node` from PATH. Baileys is
pinned to `7.0.0-rc14` (the registry's current latest release at setup); its
transitive dependencies are locked in `package-lock.json`.

### Configure and pair

Edit `groups.json` (initially `{}`) using `groups.example.json` as a guide.
Replace the example placeholder with your actual numeric group ID, including
`@g.us`. Keys must match lesson names exactly. Older IDs such as
`123456-7890@g.us` also work. Keep only the first test group's mapping until the
live test succeeds. The linked account must already be able to post in that group.

```bash
npm run pair
```

Scan the displayed QR from **WhatsApp → Linked devices → Link a device**.
Pairing sends no messages. The local session is stored in `.whatsapp/auth` and
reused by scheduled runs. If the account is logged out, scheduled runs exit with
an instruction to pair again. If pairing an expired session repeatedly fails,
stop any active reminder run, rename `.whatsapp/auth` to a private backup outside
the repository, and pair again. Keep `.whatsapp/sent.json` to retain send history.

Session files, group configuration, dependencies, and runtime files are ignored
by Git. Protect the session like a password. Baileys uses WhatsApp Web and is
not an official WhatsApp API.

### Preview, test, and send

```bash
HEADLESS=true .venv/bin/python main.py --dry-run
HEADLESS=true .venv/bin/python main.py --send-whatsapp
```

Dry-run prints the intended recipients and text without connecting to WhatsApp
or changing send history. It previews all mapped lessons, including those already
sent. `--groups /path/to/mapping.json` selects an alternate mapping; use this to
test a single group. `--dry-run` takes precedence over `--send-whatsapp`.

Messages look like:

```text
Reminder: scratch-1-177
Today, 2026-09-27 at 7pm (Dutch time)
```

Unmapped lessons are logged and skipped. No lessons means no messages. A lesson
is identified by the original dashboard date, exact name, original time, and destination group.
The display adjustment does not change the send-history identity. Success
is recorded immediately after Baileys returns a message ID; this is not a read
receipt. Reruns skip recorded successes and attempt remaining messages.
Failures are logged per recipient and return a nonzero exit code. A corrupt or
unwritable history stops sending rather than silently resetting it.

Do not delete `.whatsapp/sent.json` to retry a failed recipient: that could resend
successful reminders. A crash after delivery but before recording, or a send
timeout, leaves delivery uncertain; inspect the group before rerunning. Changing
a lesson's time or group creates a new reminder identity. There are no automatic
retries. A shared file lock prevents pairing and Python sending runs from
running concurrently. Invoke sending through Python, not the internal Node entry
point directly.

### Scheduling with cron

For a plain class-link message, Python callers can use
`whatsapp.send_links(group_id, url)`. It acquires the shared send lock and uses
the Node sender's `--send-link` mode. This mode requires one group ID and
nonempty text, sends the URL unchanged, and does not read or update reminder
history. Each invocation sends again. It uses the existing linked session,
connection timeout, and cleanup handling.

Cron can invoke the program directly using absolute paths:

```bash
HEADLESS=true /absolute/path/to/project/.venv/bin/python /absolute/path/to/project/main.py --send-whatsapp
```

Replace `/absolute/path/to/project` with your project directory. The program
loads its `.env`, group mapping, Node runtime, and WhatsApp session relative to
the project. `HEADLESS=true` avoids waiting for keyboard input. Configure the
schedule and output logging in your crontab; the computer must be awake and online.

### Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
npm test
```

Tests use mocked WhatsApp sending and connections. They cover routing, empty
results, source-zone date boundaries and Dutch daylight-saving conversions, dry-run behavior, partial
failures, persistent deduplication, invalid history, and expired sessions.
