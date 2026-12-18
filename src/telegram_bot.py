import os
import requests

TELEGRAM_API = "https://api.telegram.org"


def split_message(text, limit=3900):
    """Split a long message into chunks within Telegram's 4096-char limit."""
    chunks = []
    while len(text) > limit:
        split_at = text.rfind("\n", 0, limit)
        if split_at < limit // 2:
            split_at = limit
        chunks.append(text[:split_at])
        text = text[split_at:].lstrip()
    if text:
        chunks.append(text)
    return chunks


def send_telegram(message):
    """Send a report to the configured Telegram chat, splitting if needed."""
    if not message or not message.strip():
        raise ValueError("Cannot send an empty Telegram message")

    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    url = f"{TELEGRAM_API}/bot{token}/sendMessage"

    for chunk in split_message(message):
        response = requests.post(
            url,
            json={
                "chat_id": chat_id,
                "text": chunk,
                "disable_web_page_preview": True,
            },
            timeout=30,
        )
        response.raise_for_status()
        result = response.json()
        if not result.get("ok"):
            raise RuntimeError(f"Telegram error: {result}")
    return True
