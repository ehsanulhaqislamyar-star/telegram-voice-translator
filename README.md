# Telegram Voice Translator

A Telegram bot that translates voice notes and audio files: it transcribes the speech, translates the text and
sends back the result as a card plus a native Telegram voice note. Built with Python, aiogram 3, httpx and SQLite.

## Features

- Interactive main menu (Translate Audio, Languages, History, My Plan, Help) with Back buttons everywhere
- Live 4-step progress in a single message that is deleted when the result arrives
- Rich result card (original + translation blocks) with 🔁 translate to another language, ⇄ swap, 🏠 menu
- Language selector for 20 languages with flags: pinned quick picks, 2-column pagination, 🔍 search
- Visual quota bar in /plan, paginated history with replay, admin dashboard in /stats
- Friendly error cards (file too large/long, unsupported type, timeouts) with Try Again

## How it works

```
Telegram voice message
        │
   handlers/voice.py ── validates the file, per-user lock, quota, live progress
        │
   services/translator.py ──► api/voice2voice.py ──► your Voice2Voice backend
        │                                                (transcribe → translate → TTS)
   saves the result in SQLite, then sends text + audio back
```

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then fill in BOT_TOKEN and VOICE2VOICE_API
python bot.py
```

Python 3.12 is required (see `.python-version`).

## Environment variables

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `BOT_TOKEN` | yes | – | Telegram bot token |
| `VOICE2VOICE_API` | yes | – | Base URL of the translation backend (`https://` required, `http://localhost` allowed) |
| `VOICE2VOICE_API_KEY` | no | empty | Sent as `Authorization: Bearer <key>` |
| `ADMIN_IDS` | no | empty | Comma-separated Telegram IDs allowed to use `/premium` and `/free` |
| `DATABASE_PATH` | no | `bot.db` next to `bot.py` | SQLite file location |
| `DOWNLOAD_DIR` | no | `downloads/` next to `bot.py` | Where voice and translated audio are saved |
| `LOG_DIR` | no | `logs/` next to `bot.py` | Log files |
| `AUDIO_RETENTION_DAYS` | no | `0` (keep forever) | Delete saved audio older than N days |
| `HISTORY_RETENTION_DAYS` | no | `0` (keep forever) | Clear stored texts older than N days |
| `ENABLE_DELETE_HISTORY` | no | `false` | Adds `/deletehistory` so users can clear their own texts |
| `DOWNLOADS_WARN_MB` | no | `1024` | Log a warning when saved audio grows beyond this size |
| `FREE_REQUEST_LIMIT` / `PREMIUM_REQUEST_LIMIT` | no | `5` / `30` | Requests per 10 minutes |
| `BURST_MAX_REQUESTS` | no | `6` | Attempts of any status per 60 seconds |
| `MAX_CONCURRENT_JOBS` | no | `2` | Parallel backend jobs |
| `LOG_MAX_BYTES` / `LOG_BACKUP_COUNT` | no | `10000000` / `20` | Log rotation |
| `ALLOW_INSECURE_API` | no | `false` | Allow a plain `http://` backend URL (not recommended) |
| `PROGRESS_STAGE_DELAY` | no | `4` | Seconds before the progress message moves to "Translating text" |

## Commands

| Command | Description |
|---|---|
| `/start` | Main menu |
| `/languages` | Choose source and target language |
| `/history` | Recent translations (view, play again, translate to another language) |
| `/plan` | Quota with a usage bar |
| `/help` | How to use the bot |
| `/stats` | Admin only: users, translations, top pairs, API health |
| `/premium USER_ID [DAYS]`, `/free USER_ID` | Admin only |
| `/deletehistory` | Only when `ENABLE_DELETE_HISTORY=true` |

## Voice output

Results are sent with `sendVoice`, so they play in Telegram's native voice player. If `ffmpeg` is installed the
MP3 from the API is converted to OGG/OPUS first (the converted copy is temporary; the saved MP3 is kept).
Without `ffmpeg` the MP3 is sent as is, which Telegram also plays as a voice message.

## Limits

- Voice notes and audio files (WAV, MP3, OGG, M4A): up to 60 seconds and 12 MB.
- Free plan: 5 requests per 10 minutes. Premium: 30 requests per 10 minutes.
- One request at a time per user; at most 6 attempts per minute.
- Saved files are named `<id>_in_*` (your recording) and `<id>_out_*.mp3` (the translation), which is what
  lets History replay a result and "Translate to Another Language" reuse the recording.

## Data and retention

Nothing the bot saves is deleted by default: the SQLite database (settings, history, subscriptions), the
downloaded voice messages and the translated audio all stay on disk. Retention is opt-in through the
variables above. The database schema is created with `CREATE ... IF NOT EXISTS` and is never altered, so an
existing `bot.db` keeps working untouched.

On hosts with an ephemeral disk (for example Heroku) files are lost on every restart. Put `DATABASE_PATH`
and `DOWNLOAD_DIR` on a persistent volume, or use a host that provides one.

## Development

```bash
pip install -r requirements-dev.txt
ruff check . && ruff format --check .
pytest -q
```

To update the pinned dependencies: edit `requirements.in`, then run
`pip-compile requirements.in -o requirements.txt --no-header --no-annotate --strip-extras`.

## License

MIT, see `LICENSE`.
