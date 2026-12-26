# HackRadar — guide for Claude Code

## What this project is

HackRadar finds hackathons and sends Telegram alerts when a new one matches a user's preferences. Owner: Nikhil, a B.Tech CSE student in Kerala, India, with little money and limited time. The goal is to only surface hackathons he can realistically attend during the semester (nearby offline ones, or online ones), with low or no cost.

The repo started as `tathva-monitor` (it watched NIT Calicut's Tathva fest workshops). Tathva is over; the project is now a general hackathon monitor. The GitHub repo was renamed to `nikhilkswork/hack-radar` (Dec 2026).

## Stack

- Python 3.12, FastAPI (`app/main.py`, `app/api/`), SQLAlchemy 2 + psycopg3
- PostgreSQL in production via `DATABASE_URL` (Supabase/Neon); SQLite fallback locally (`sqlite:///hackradar.db`)
- Telegram Bot API for alerts (`app/notifications/`) and a bot worker for user commands (`app/bot/runner.py`, deployed on Render via `render.yaml`)
- GitHub Actions cron (`.github/workflows/monitor.yml`) runs `python -m app.monitor`
- Tests: pytest (`tests/`)

## Layout

- `app/monitor.py` — CLI entry point for one discovery run
- `app/monitoring/runner.py` — the cycle: fetch every enabled source, normalize, dedupe, save, match users, send notifications
- `app/sources/` — one adapter per site (`devfolio`, `unstop`, `devpost`, `mlh`, `hack2skill`, `kaggle`, `generic`, `tathva`), registered in `registry.py`, all subclass `base.SourceAdapter` and return `app.models.hackathon.HackathonEvent`
- `app/database/` — `schema.py` (User, UserPreference, Source, Hackathon, ...), `crud.py`, `init_db.py` (creates tables, seeds sources)
- `app/matching/matcher.py` — matches events to user preferences
- `app/notifications/` — `telegram.py` (API client), `sender.py` (dispatch)
- `app/seed_demo.py` — demo data (`is_demo=True`)
- Root-level `tathva.py`, `monitor.py`, `telegram.py`, `database.py`, `known_workshops.json`, `setup_initial.py`, `cloud_start.py` — legacy files from the Tathva version. Check if anything still imports them before removing.

## Secrets (GitHub Actions → Settings → Secrets and variables → Actions)

- `DATABASE_URL` — Postgres connection string. If empty, SQLAlchemy crashes.
- `TELEGRAM_BOT_TOKEN` — from @BotFather. The old bot was frozen by Telegram; a new bot is being created.
- `TELEGRAM_CHAT_ID` — owner's chat ID.

Never print, log or commit secret values. Keep `.env` out of git.

## Known history

- Every scheduled run failed (~280 runs) because `Tuple` was used without being imported in `app/models/hackathon.py` and `app/notifications/telegram.py`. The fix had not actually reached GitHub; it was re-applied on 2026-12-19 and the monitor now runs end to end with all tests passing.
- The workflow was disabled on GitHub after repeated failures.
- The old Telegram bot account was frozen (likely flagged as spam). Alerts included a "[DEMO EVENT]" message, so demo data may have reached real users.

## Rules for alerts (important — avoid another frozen bot)

- Send each event to each user at most once. Check the notifications table before sending.
- Never send demo events (`is_demo=True`) to real chats.
- Cap messages per run (e.g. 10) and respect Telegram's rate limits / 429 `retry_after`.
- If the bot token is invalid (401/403), log a clear error and skip sending, but don't fail the whole discovery run.

Status (2026-12-19): all four are implemented. `SendBudget` in `app/notifications/sender.py` caps a run at `MAX_NOTIFICATIONS_PER_RUN` (default 10) and stops on 401 or repeated 429. A 403 pauses that user. `TelegramNotifier.send_message` waits for short `retry_after` values and spaces sends 1.1s apart. Demo events return early. Limitation: matches held back by the cap are not queued for the next run.

To test without Telegram: `python -m app.preview --locations Kerala,Online --show-messages` (sends and saves nothing).

## Rules for sources

- Prefer official APIs, RSS or public JSON. Check robots.txt and terms.
- Rate limit, set a clear User-Agent, cache where possible.
- One source failing must never crash the run (already the design — keep it).
- Dedupe across sources by `dedup_key`, then fuzzy match title + start date.

## Next features (in order)

1. ~~Disable the Tathva source.~~ Done 2026-12-19: off by default, and `RETIRED_SOURCES` in `app/database/crud.py` switches it off in existing databases on startup. The adapter is kept so old rows still work.
2. Location filter for Kerala: prefer offline events in Kerala, online events open to India, and flag far-away events (Bengaluru, Chennai, etc.) separately. First version done 2026-12-19: `app/matching/location.py` puts each event in a tier (kerala / online / india_far / india_unknown / abroad / unknown); the matcher's Kerala/Online/India/International preferences use it, and alerts show a "Reach" line. Still to do: a "nearby" tier for border cities (Coimbatore, Mangaluru, Nagercoil), Devfolio events that only say "In-Person", and later real travel time from the user's home city.
3. Cost fields: entry fee, food/accommodation provided, travel reimbursement.
4. Skip events whose registration deadline has passed.

## Local setup

- Use `.venv/` (Python 3.13; CI uses 3.12): `.venv/bin/python -m pip install -r requirements.txt pyflakes httpx2`. The old `venv/` folder was copied from `~/tathva-monitor` and its scripts point there, so don't use it.
- `httpx2` is needed by FastAPI's `TestClient` (used in `tests/test_api.py`) with current FastAPI/Starlette.
- With no `.env`, the app uses SQLite (`hackradar.db`) and has no Telegram token, so local runs send no messages.

## Working style

- Small steps. After each change: run `python -m pyflakes app` (no undefined names; there are ~30 old unused-import warnings), `python -m pytest -q`, and `python -m app.monitor` locally with SQLite.
- Explain what you changed and why in plain words.
- Ask before adding paid services, new big dependencies, or deleting files.
- Don't push or trigger workflows without asking.
