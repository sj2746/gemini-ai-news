# Gemini AI Daily News Automation

Automatically gathers recent AI news from free official & tech RSS/Atom feeds, summarizes and deduplicates them with **Free-Tier Gemini** (`gemini-3.8-flash`), and delivers a daily 5-minute briefing to Telegram at 7:00 AM IST.

## Features

- 100% free to run (uses public RSS/Atom feeds + Gemini API Free Tier + GitHub Actions).
- Daily automated execution at 7:00 AM IST (`Asia/Kolkata`).
- Covers OpenAI, Google Gemini/DeepMind, Anthropic, Meta/xAI, NVIDIA, AI agents & coding tools, startups, research (arXiv), and Indian AI news.
- Verified source URLs and publication dates directly from fetched feeds.
- Duplicate headline & URL tracking with 14-day history persistence via GitHub Actions cache.
- Automatic message splitting for Telegram's 4096-character limit.
- Manual workflow execution via `workflow_dispatch`.

## Project Structure

```text
gemini-ai-news/
├── .github/
│   └── workflows/
│       └── daily-news.yml
├── src/
│   ├── __init__.py
│   ├── feeds.py
│   ├── news.py
│   └── telegram_bot.py
├── data/
│   └── history.json
├── main.py
├── requirements.txt
├── .gitignore
└── README.md
```

## Setup

### 1. Create a Telegram bot

1. Open Telegram and search for `@BotFather`.
2. Send `/newbot` and follow the instructions to copy your bot token.
3. Open your newly created bot and send `/start`.
4. Open `https://api.telegram.org/botYOUR_TOKEN/getUpdates` in your browser and copy `message.chat.id` as your `TELEGRAM_CHAT_ID`.

> Do not share your bot token or `getUpdates` URL publicly.

### 2. Configure GitHub Secrets & Variables

1. Push this repository to GitHub (e.g., named `gemini-ai-news`).
2. Open **Settings → Secrets and variables → Actions**.
3. Add the following **Repository secrets**:
   - `GEMINI_API_KEY` — Your free Gemini API key from Google AI Studio.
   - `TELEGRAM_BOT_TOKEN` — Your Telegram bot token.
   - `TELEGRAM_CHAT_ID` — Your Telegram chat ID.
4. Optionally add a **Repository variable**:
   - `GEMINI_MODEL` — Defaults to `gemini-3.8-flash` if omitted.

### 3. Run the automation

1. Open your GitHub repository → **Actions** → **Daily Gemini AI News**.
2. Click **Run workflow** to test immediately.
3. Afterward, GitHub Actions runs automatically every day at 7:00 AM IST (`Asia/Kolkata`).

## Security

- Keep all API keys in GitHub Secrets.
- Never commit credentials or `.env` files to the repository.
- Do not print environment variables in workflow logs.
- Rotate compromised tokens immediately.
