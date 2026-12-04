"""Finnhub 공식 미국주식 뉴스 수집기 (무료 API 티어 지원)."""

from datetime import datetime, timezone
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from src.models import EventItem

FINNHUB_GENERAL_NEWS_URL = "https://finnhub.io/api/v1/news"
FINNHUB_COMPANY_NEWS_URL = "https://finnhub.io/api/v1/company-news"


def _http_get_json(url: str) -> list[dict]:
    req = Request(url, headers={"Accept": "application/json"})
    with urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data if isinstance(data, list) else []


def fetch_finnhub_news(
    api_key: str,
    watchlist: tuple[str, ...] = (),
    limit: int = 20,
) -> list[EventItem]:
    if not api_key:
        return []

    raw_items: list[tuple[str, dict]] = []
    if watchlist:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        for ticker in watchlist:
            qs = urlencode({"symbol": ticker, "from": today, "to": today, "token": api_key})
            for item in _http_get_json(f"{FINNHUB_COMPANY_NEWS_URL}?{qs}")[:limit]:
                raw_items.append((ticker, item))
    else:
        qs = urlencode({"category": "general", "token": api_key})
        for item in _http_get_json(f"{FINNHUB_GENERAL_NEWS_URL}?{qs}")[:limit]:
            related = str(item.get("related", "")).split(",")[0].strip().upper()
            raw_items.append((related, item))

    events: list[EventItem] = []
    for ticker, item in raw_items:
        ts = item.get("datetime")
        if isinstance(ts, (int, float)):
            published_at = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
        else:
            published_at = datetime.now(timezone.utc).isoformat()

        events.append(
            EventItem(
                source="finnhub",
                external_id=str(item.get("id", item.get("url", ""))),
                ticker=ticker,
                headline=str(item.get("headline", "")).strip(),
                summary=str(item.get("summary", "")).strip()[:600],
                url=str(item.get("url", "")).strip(),
                published_at=published_at,
            )
        )
    return events
