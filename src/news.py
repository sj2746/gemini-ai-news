import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from src.feeds import fetch_recent_articles

try:
    IST = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:
    IST = timezone(timedelta(hours=5, minutes=30), name="IST")

HISTORY_FILE = Path("data/history.json")
MAX_HISTORY_DAYS = 14
SECTION_HEADERS = {
    "daily ai intelligence",
    "top ai news",
    "ai tools & model releases",
    "business & startups",
    "ai india",
    "today's takeaways",
    "what to watch",
    "verified sources",
}


def get_model_name():
    """Return configured Gemini model, falling back when env var is empty."""
    return os.getenv("GEMINI_MODEL") or "gemini-3.8-flash"


def get_model_candidates():
    """Return primary model followed by deduplicated Free-Tier Flash fallbacks."""
    candidates = [get_model_name(), "gemini-3.5-flash-lite", "gemini-flash-latest"]
    return list(dict.fromkeys(candidates))


def _generate_report_text(client, prompt):
    """Generate report text with brief retries and model fallback on transient 503/429 errors."""
    last_error = None
    for model in get_model_candidates():
        for attempt in range(2):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(temperature=0.2),
                )
                text = (response.text or "").strip()
                if not text:
                    raise RuntimeError(f"Gemini model {model} returned an empty report")
                if model != get_model_name():
                    print(f"Used fallback Gemini model: {model}")
                return text
            except genai_errors.APIError as exc:
                last_error = exc
                if exc.code in (429, 500, 503, 504):
                    print(f"Warning: {model} failed with HTTP {exc.code} (attempt {attempt + 1}); retrying/falling back...")
                    if attempt == 0:
                        time.sleep(3)
                        continue
                    break
                raise
    raise last_error or RuntimeError("All Gemini model candidates failed")


def load_history():
    """Load previously reported story metadata from disk."""
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(HISTORY_FILE.read_text("utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _parse_iso_date(value):
    """Parse an ISO timestamp string as an IST-aware datetime."""
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=IST)
    return parsed


def save_history(history):
    """Persist story history pruned to MAX_HISTORY_DAYS."""
    cutoff = datetime.now(IST) - timedelta(days=MAX_HISTORY_DAYS)
    filtered = []
    for item in history:
        if not isinstance(item, dict):
            continue
        parsed_date = _parse_iso_date(item.get("date"))
        if parsed_date and parsed_date >= cutoff:
            filtered.append(item)

    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text(json.dumps(filtered, indent=2), encoding="utf-8")


def normalize(text):
    """Normalize text for deduplication fingerprinting."""
    text = text.lower().strip()
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def fingerprint(text):
    """Return a deterministic SHA-256 fingerprint for a headline."""
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def get_previous_headlines(history):
    """Return up to the last 100 recorded headlines."""
    return [item["headline"] for item in history[-100:] if item.get("headline")]


def extract_story_headlines(report):
    """Extract story-level headlines from the generated report, skipping section headers."""
    candidates = []
    for match in re.findall(r"(?m)^#{3,4}\s+(.+)$", report):
        candidates.append(match.strip())

    if not candidates:
        for match in re.findall(r"(?m)^(?:\d+\.\s+|\-\s+)(?:\*\*|Headline:\s*)([^\n*]+)", report):
            candidates.append(match.strip())

    headlines = []
    seen = set()
    for raw in candidates:
        cleaned = raw.strip(" *:-")
        if not cleaned or normalize(cleaned) in SECTION_HEADERS:
            continue
        fp = fingerprint(cleaned)
        if fp not in seen:
            seen.add(fp)
            headlines.append(cleaned)
    return headlines


def _filter_unseen_articles(articles, history):
    """Drop articles whose URL or headline fingerprint already exists in history."""
    seen_fps = {item.get("fingerprint") for item in history if item.get("fingerprint")}
    seen_urls = {item.get("url") for item in history if item.get("url")}
    fresh = []
    for article in articles:
        if article["url"] in seen_urls or fingerprint(article["title"]) in seen_fps:
            continue
        fresh.append(article)
    return fresh


def _format_articles_for_prompt(articles):
    """Format fetched articles into a compact numbered list for Gemini."""
    lines = []
    for idx, article in enumerate(articles, start=1):
        summary = article["summary"] or "No summary provided."
        lines.append(
            f"[{idx}] {article['title']}\n"
            f"Source: {article['source']} | Published: {article['published']}\n"
            f"URL: {article['url']}\n"
            f"Summary: {summary}"
        )
    return "\n\n".join(lines)


def generate_news():
    """Fetch recent AI RSS news, synthesize a briefing with Free-Tier Gemini, and update history."""
    now = datetime.now(IST)
    history = load_history()
    previous = get_previous_headlines(history)
    previous_text = "\n".join(f"- {headline}" for headline in previous[-60:]) or "No previous reports."

    articles = fetch_recent_articles(hours=36, max_total=60)
    fresh_articles = _filter_unseen_articles(articles, history)
    if not fresh_articles:
        raise RuntimeError("No new AI articles found across configured feeds.")

    feed_block = _format_articles_for_prompt(fresh_articles)
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    prompt = f"""
You are my professional AI news research analyst.
Current time: {now.isoformat()} (Timezone: Asia/Kolkata).

Below are verified AI news articles and papers collected from official company blogs, tech press, arXiv, and news feeds in the past 36 hours.

PREVIOUSLY REPORTED HEADLINES (avoid repeating unless there is a major new development):
{previous_text}

VERIFIED SOURCE ARTICLES:
{feed_block}

RULES:
- Select up to 10 of the most important stories ONLY from the VERIFIED SOURCE ARTICLES above.
- Cover multiple areas where available: OpenAI/ChatGPT, Google Gemini/DeepMind, Anthropic/Claude, Meta AI/xAI, Microsoft AI, NVIDIA/AI chips, AI agents & coding tools, startups/funding, research/robotics, and Indian AI developments.
- Prefer official company announcements and primary reporting over repetitive commentary.
- Never invent facts, dates, quotes, or URLs. Copy exact Source URLs from the articles above.
- Use publication dates from the articles where available.
- If fewer than 5 important stories exist, report fewer.
- Keep the entire briefing concise enough for a 5-minute read and clean for Telegram plain-text reading.

REPORT FORMAT:
DAILY AI INTELLIGENCE — {now.strftime("%d %B %Y")}

## TOP AI NEWS
For each story (up to 10):
### Story Headline
- What happened? (2-3 crisp sentences)
- Why it matters (1 sentence)
- Source: <Source Name> (<Published>)
- URL: <Exact URL from above>

## AI TOOLS & MODEL RELEASES
Important new launches and capabilities (bullet points with URL).

## BUSINESS & STARTUPS
Major funding, deals, and partnerships (bullet points with URL).

## AI INDIA
Important Indian developments (bullet points with URL; if none in today's batch, state briefly).

## TODAY'S TAKEAWAYS
Five concise bullet points.

## WHAT TO WATCH
One or two upcoming developments.
"""

    report = _generate_report_text(client, prompt)

    url_by_norm_title = {normalize(a["title"]): a["url"] for a in fresh_articles}
    for headline in extract_story_headlines(report):
        history.append(
            {
                "headline": headline,
                "fingerprint": fingerprint(headline),
                "url": url_by_norm_title.get(normalize(headline), ""),
                "date": now.isoformat(),
            }
        )

    save_history(history)
    return report
