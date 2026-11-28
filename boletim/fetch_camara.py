"""Fetch source material from the São Paulo City Council (Câmara Municipal).

Two sources, both public:
  1. News posts, via the site's WordPress JSON API (full text, date, link).
  2. The public-hearings agenda page, as plain text (Claude extracts the items).
"""
import re
from datetime import datetime, timedelta, timezone
from html import unescape

import requests

BASE = "https://www.saopaulo.sp.leg.br"
HEADERS = {"User-Agent": "BoletimPaulistano/0.1 (jornalismo local; contato: editor@example.com)"}
BRT = timezone(timedelta(hours=-3))


def strip_html(html: str) -> str:
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def fetch_posts(hours: int = 48, session=requests) -> list[dict]:
    """News posts published in the last `hours` hours, newest first."""
    after = (datetime.now(BRT) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")
    r = session.get(
        f"{BASE}/wp-json/wp/v2/posts",
        params={"after": after, "per_page": 50, "_fields": "date,link,title,content"},
        headers=HEADERS,
        timeout=30,
    )
    r.raise_for_status()
    return [
        {
            "date": p["date"],
            "url": p["link"],
            "title": unescape(p["title"]["rendered"]),
            "text": strip_html(p["content"]["rendered"])[:6000],
        }
        for p in r.json()
    ]


def agenda_text_from_html(html: str) -> str:
    """Cut the upcoming-hearings block out of the agenda page."""
    text = strip_html(html)
    start = text.find("Agenda de Audiências")
    end = text.find("TODAS AS AUDIÊNCIAS")
    if start == -1:
        return text[:6000]
    return text[start:end if end > start else start + 6000]


def fetch_agenda(session=requests) -> dict:
    url = f"{BASE}/audienciaspublicas/"
    r = session.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return {"url": url, "text": agenda_text_from_html(r.text)}
