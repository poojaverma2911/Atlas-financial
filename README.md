# Atlas — AI Financial Assistant for Telegram

Atlas is a conversational AI financial assistant that lives inside Telegram. It behaves like an
experienced financial analyst / executive assistant: it remembers you, proactively surfaces what
matters, researches companies, reads your documents, and can act on your behalf across Gmail,
Calendar, Drive, and Sheets — all through plain conversation. No slash commands, no menus, no buttons.

---

## How it works (architecture)

```
Telegram (text / voice / image / document)
        │
        ▼
app/bot/handlers.py  ──────────────►  app/services/voice.py   (voice → text, Whisper)
        │                              app/services/documents.py (PDF/DOCX/XLSX → text)
        ▼
app/ai/llm_client.py      (the agent — Groq tool-use loop)
        │
        ├── app/ai/memory.py      → builds personalized context (profile, watchlist, notes, history)
        ├── app/ai/tools.py       → tool schemas + dispatch to real services
        │        ├── app/services/financial_data.py     (yfinance / Finnhub / Alpha Vantage / SEC EDGAR)
        │        └── app/services/integrations/*.py     (Gmail, Calendar, Drive, Sheets via Google OAuth)
        ▼
app/database.py + app/models.py   (SQLite by default, swappable to Postgres/MySQL)
        │
        ▼
app/services/scheduler.py  → proactive daily briefs, reminders, watchlist price alerts (APScheduler)
```

Everything — onboarding, research, document Q&A, watchlist management, reminders, and integrations —
flows through **one** conversational agent (`handle_user_message`) that decides which tools to call.
There's no separate command router: the model reads the message, decides what it needs (a stock quote,
a saved preference, an email search, a calendar event), calls the relevant tool, and replies naturally.

Runs on **Groq**'s free tier — `openai/gpt-oss-120b` for text + tool-calling, `qwen/qwen3.6-27b` for
image turns, and Groq-hosted Whisper for voice — all under a single free API key, no card required.

## Quick start

```bash
git clone <this repo>
cd atlas-financial-assistant
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# fill in TELEGRAM_BOT_TOKEN (from @BotFather) and GROQ_API_KEY at minimum
# get a free Groq key at https://console.groq.com/keys — no card required

mkdir -p data/uploads
python -m app.main
```

Then message your bot on Telegram. `/start` triggers a natural greeting; after that, just talk to it.

### Web dashboard (for quick testing, no Telegram needed)

Once the server is running, open **http://localhost:8000** in a browser. It's a dark, trading-desk
styled test surface — a live market ticker up top, a chat panel, and a sidebar that reflects your
profile, watchlist, alerts/reminders, and connected integrations in real time as you chat. It talks
to the exact same agent and database as the Telegram bot (each browser gets its own session, stored
in `localStorage`), so it's a fast way to demo or debug without a phone.

Voice messages, image uploads, and proactive daily briefs only run through the real Telegram bot —
the dashboard is intentionally text-only, since that's the one thing a browser tab can't natively do
the way Telegram does.

### Optional setup

- **Voice messages**: work out of the box once `GROQ_API_KEY` is set — transcription runs on Groq's
  hosted Whisper, no separate provider needed. Without a key, the bot politely asks the user to type instead.
- **Gmail / Calendar / Drive / Sheets**: create an OAuth 2.0 Client in Google Cloud Console, download
  `credentials.json` into the project root, and set `GOOGLE_OAUTH_REDIRECT_URI` to point at your running
  server's `/integrations/google/callback`. The assistant offers these conversationally during onboarding
  or on request; connecting is one tap on a link, no forms.
- **Richer financial data**: add `FINNHUB_API_KEY` / `ALPHA_VANTAGE_API_KEY` for deeper fundamentals —
  the core experience (quotes, fundamentals, news, market indices) already works with yfinance alone,
  no key required.

## What's implemented, mapped to the brief

| Spec section | Implementation |
|---|---|
| Onboarding | Fully conversational, driven by the model + `update_user_profile` tool. No forms. User can skip anytime and just start chatting — onboarding continues to fill in gradually via `update_memory_notes`. |
| Daily intelligence | `services/scheduler.py` cron-checks every user's `briefing_time` each minute and calls `generate_daily_brief`, which pulls live market/watchlist data and **skips sending entirely** if nothing's notable. |
| Natural conversations | Single Groq tool-use agent (`ai/llm_client.py`), full conversation history + personalization injected every turn via `ai/memory.py`. Asks clarifying questions on ambiguous requests (system prompt rule). |
| Text / voice / image only | `bot/telegram_client.py` registers only `TEXT`, `VOICE`, `PHOTO`, `DOCUMENT` handlers — no inline buttons, no slash commands beyond the unavoidable Telegram-native `/start`. |
| Company & market research | Tools: `get_stock_quote`, `get_company_overview`, `get_recent_news`, `compare_companies`, `get_sec_filings`, `get_market_indices`. |
| Financial document intelligence | `services/documents.py` extracts PDF/DOCX/XLSX; uploads are summarized immediately and stored for follow-up Q&A via `get_latest_uploaded_document`. |
| Live financial info | `services/financial_data.py` (yfinance, optional Finnhub/Alpha Vantage/SEC EDGAR) — never fabricated, tool-fetched every time. |
| Integrations | Gmail, Google Calendar, Google Drive, Google Sheets via shared OAuth flow (`services/integrations/`), offered conversationally, connect via one link. |
| Personalization | `User.memory_notes`, `WatchlistItem`, and profile fields accumulate over time and are injected into every prompt. |
| Watchlists / alerts / reminders | `WatchlistItem`, `Alert` (price-move %), `Reminder` (one-off) models + scheduler jobs that proactively message the user. |
| Database | SQLAlchemy models for users, messages, watchlist, documents, integrations, alerts, reminders — SQLite by default, one env var away from Postgres/MySQL. |
| Scheduling | APScheduler background jobs for briefs, reminders, and alerts. |

## Project structure

```
app/
  main.py                 FastAPI app: boots the Telegram bot + scheduler, hosts OAuth callback
  config.py                Env-based settings
  database.py, models.py   SQLAlchemy setup + schema
  bot/
    telegram_client.py      Registers the 4 allowed handler types (+ /start)
    handlers.py              Text / voice / photo / document handlers
  ai/
    llm_client.py             The agent loop (system prompt + tool-use, runs on Groq)    tools.py                 Tool schemas + dispatch to services
    memory.py                Builds personalized context injected every turn
  services/
    financial_data.py        Market data (yfinance / Finnhub / Alpha Vantage / SEC EDGAR)
    documents.py              PDF/DOCX/XLSX extraction
    voice.py                  Whisper transcription
    scheduler.py              Daily briefs, reminders, watchlist alerts
    user_service.py           get_or_create_user
    integrations/
      google_oauth.py          Shared OAuth flow
      gmail.py, calendar.py, drive.py, sheets.py
  static/
    index.html, style.css, app.js   Web dashboard (test surface, served at /)
```

## Notes on scope

This is a hackathon prototype, not a production system: OAuth tokens are stored as plain JSON in the
database (would be encrypted at rest in production), there's no multi-instance job locking on the
scheduler, and error handling favors clarity over exhaustive edge-case coverage. The architecture is
deliberately modular so any of these would be a targeted, contained change rather than a rewrite.
