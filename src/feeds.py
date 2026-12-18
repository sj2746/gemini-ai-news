from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html
import re
import xml.etree.ElementTree as ET

import requests

ATOM_NS = "{http://www.w3.org/2005/Atom}"
DC_DATE = "{http://purl.org/dc/elements/1.1/}date"

# Ordered by priority: official AI labs first, then tech/AI press, India AI, research, and GNews.
FEEDS = [
    ("OpenAI", "https://openai.com/news/rss.xml", "official", 6),
    ("Google AI", "https://blog.google/technology/ai/rss/", "official", 6),
    ("DeepMind", "https://deepmind.google/blog/rss.xml", "official", 6),
    ("NVIDIA", "https://blogs.nvidia.com/feed/", "official", 5),
    ("Hugging Face", "https://huggingface.co/blog/feed.xml", "official", 5),
    ("VentureBeat AI", "https://venturebeat.com/category/ai/feed/", "press", 6),
    ("The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml", "press", 6),
    ("MIT Tech Review", "https://www.technologyreview.com/topic/artificial-intelligence/feed", "press", 5),
    ("Analytics India Mag", "https://analyticsindiamag.com/feed/", "india", 6),
    ("arXiv cs.AI", "https://rss.arxiv.org/rss/cs.AI", "research", 4),
    (
        "Google News AI",
        "https://news.google.com/rss/search?q=OpenAI+OR+Anthropic+OR+Claude+OR+Gemini+OR+NVIDIA+OR+%22Meta+AI%22+OR+xAI+OR+Microsoft+AI+OR+%22AI+agents%22+OR+%22AI+coding%22+when:1d&hl=en-US&gl=US&ceid=US:en",
        "aggregator",
        12,
    ),
    (
        "Google News India AI",
        "https://news.google.com/rss/search?q=India+AI+OR+IndiaAI+OR+%22AI+startup+India%22+when:2d&hl=en-IN&gl=IN&ceid=IN:en",
        "india",
        8,
    ),
]


def _clean_text(raw, max_len=280):
    """Strip HTML tags, unescape entities, and collapse whitespace."""
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<[^>]+>", " ", text)
    text = " ".join(text.split())
    if len(text) > max_len:
        return text[: max_len - 3].rstrip() + "..."
    return text


def _parse_date(raw):
    """Parse RFC-2822 or ISO-8601 feed timestamps into UTC-aware datetimes."""
    if not raw:
        return None
    raw = raw.strip()
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _extract_atom_link(entry):
    """Return the primary alternate URL from an Atom <entry>."""
    for link in entry.findall(f"{ATOM_NS}link"):
        rel = link.attrib.get("rel", "alternate")
        href = link.attrib.get("href", "").strip()
        if href and rel == "alternate":
            return href
    for link in entry.findall(f"{ATOM_NS}link"):
        href = link.attrib.get("href", "").strip()
        if href:
            return href
    return ""


def _parse_feed(source_name, category, xml_bytes, cutoff, limit):
    """Parse RSS 2.0 or Atom XML bytes into normalized article dictionaries."""
    root = ET.fromstring(xml_bytes)
    articles = []

    for item in root.findall(".//item"):
        title = _clean_text(item.findtext("title"), max_len=180)
        url = (item.findtext("link") or "").strip()
        pub_raw = item.findtext("pubDate") or item.findtext(DC_DATE)
        pub_dt = _parse_date(pub_raw)
        summary = _clean_text(item.findtext("description"))
        if not title or not url:
            continue
        if pub_dt and pub_dt < cutoff:
            continue
        articles.append(
            {
                "source": source_name,
                "category": category,
                "title": title,
                "url": url,
                "published": pub_dt.strftime("%Y-%m-%d %H:%M UTC") if pub_dt else "Recent",
                "published_dt": pub_dt,
                "summary": summary,
            }
        )

    for entry in root.findall(f".//{ATOM_NS}entry"):
        title = _clean_text(entry.findtext(f"{ATOM_NS}title"), max_len=180)
        url = _extract_atom_link(entry)
        pub_raw = entry.findtext(f"{ATOM_NS}published") or entry.findtext(f"{ATOM_NS}updated")
        pub_dt = _parse_date(pub_raw)
        summary = _clean_text(
            entry.findtext(f"{ATOM_NS}summary") or entry.findtext(f"{ATOM_NS}content")
        )
        if not title or not url:
            continue
        if pub_dt and pub_dt < cutoff:
            continue
        articles.append(
            {
                "source": source_name,
                "category": category,
                "title": title,
                "url": url,
                "published": pub_dt.strftime("%Y-%m-%d %H:%M UTC") if pub_dt else "Recent",
                "published_dt": pub_dt,
                "summary": summary,
            }
        )

    # Sort newest first within the feed before taking top `limit` items.
    articles.sort(
        key=lambda a: a["published_dt"] or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    return articles[:limit]


def _fetch_one(feed_spec, cutoff):
    """Fetch and parse a single feed, returning [] on transient errors."""
    source_name, url, category, limit = feed_spec
    try:
        resp = requests.get(
            url,
            timeout=12,
            headers={"User-Agent": "gemini-ai-news/1.0 (+https://github.com)"},
        )
        resp.raise_for_status()
        return _parse_feed(source_name, category, resp.content, cutoff, limit)
    except Exception as exc:
        print(f"Warning: failed to fetch {source_name}: {exc}")
        return []


def fetch_recent_articles(hours=36, max_total=60):
    """Fetch recent AI articles concurrently across all configured free feeds."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    collected = []

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(_fetch_one, spec, cutoff) for spec in FEEDS]
        for future in as_completed(futures):
            collected.extend(future.result())

    # Deduplicate by URL and normalized title while prioritizing newest articles.
    collected.sort(
        key=lambda a: a["published_dt"] or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )

    seen_urls = set()
    seen_titles = set()
    unique = []
    for article in collected:
        norm_title = re.sub(r"[^a-z0-9]+", " ", article["title"].lower()).strip()
        if article["url"] in seen_urls or norm_title in seen_titles:
            continue
        seen_urls.add(article["url"])
        seen_titles.add(norm_title)
        article.pop("published_dt", None)
        unique.append(article)
        if len(unique) >= max_total:
            break

    return unique
