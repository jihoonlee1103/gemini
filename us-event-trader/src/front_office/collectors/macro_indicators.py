"""미국 거시경제 공식 지표 수집기 (FRED 연준 공식 API + Finnhub 경제 캘린더 / S&P Global PMI)."""

from datetime import datetime, timedelta, timezone
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from src.models import EventItem, MacroIndicator

FRED_OBS_URL = "https://api.stlouisfed.org/fred/series/observations"
FINNHUB_ECON_CAL_URL = "https://finnhub.io/api/v1/calendar/economic"

CORE_FRED_SERIES: tuple[tuple[str, str, str, str], ...] = (
    ("FEDFUNDS", "미국 연준 기준금리 (Fed Funds Rate)", "fed", "%"),
    ("ICSA", "미국 주간 신규 실업급여 청구건수", "labor", "건"),
    ("UNRATE", "미국 실업률", "labor", "%"),
    ("PAYEMS", "미국 비농업 고용자 수 (Nonfarm Payrolls)", "labor", "천명"),
    ("CPIAUCSL", "미국 소비자물가지수 (CPI)", "inflation", "지수"),
    ("PCEPI", "미국 PCE 물가지수 (연준 핵심 물가지표)", "inflation", "지수"),
    ("HSN1F", "미국 신규 주택 판매건수", "housing", "천채"),
    ("EXHOSLUSM495S", "미국 기존 주택 판매건수", "housing", "채"),
)

KEY_CALENDAR_KEYWORDS = (
    "fed",
    "fomc",
    "interest rate",
    "cpi",
    "pce",
    "inflation",
    "jobless claims",
    "initial claims",
    "nonfarm",
    "unemployment",
    "home sales",
    "housing starts",
    "s&p global",
    "pmi",
    "ism",
    "gdp",
    "retail sales",
)


def _http_get_json(url: str) -> dict:
    req = Request(url, headers={"Accept": "application/json"})
    with urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_fred_indicators(fred_api_key: str) -> list[MacroIndicator]:
    if not fred_api_key:
        return []

    indicators: list[MacroIndicator] = []
    for series_id, name_ko, category, unit in CORE_FRED_SERIES:
        qs = urlencode(
            {
                "series_id": series_id,
                "api_key": fred_api_key,
                "file_type": "json",
                "sort_order": "desc",
                "limit": 5,
            }
        )
        try:
            data = _http_get_json(f"{FRED_OBS_URL}?{qs}")
            obs = [o for o in data.get("observations", []) if o.get("value") not in (None, "", ".")]
            if not obs:
                continue
            latest = obs[0]
            prev = obs[1] if len(obs) > 1 else None
            indicators.append(
                MacroIndicator(
                    series_id=series_id,
                    name_ko=name_ko,
                    category=category,
                    value=float(latest["value"]),
                    prev_value=float(prev["value"]) if prev else None,
                    estimate=None,
                    unit=unit,
                    observation_date=str(latest["date"]),
                    source="fred",
                )
            )
        except Exception as exc:
            print(f"[매크로 수집 경고] FRED {series_id} 조회 실패: {exc}")

    return indicators


def _categorize_calendar_event(event_name: str) -> str:
    low = event_name.lower()
    if any(k in low for k in ("fed", "fomc", "interest rate")):
        return "fed"
    if any(k in low for k in ("cpi", "pce", "inflation")):
        return "inflation"
    if any(k in low for k in ("jobless", "claims", "nonfarm", "unemployment")):
        return "labor"
    if any(k in low for k in ("home", "housing")):
        return "housing"
    if any(k in low for k in ("s&p global", "pmi", "ism")):
        return "pmi"
    return "growth"


def fetch_us_economic_calendar(finnhub_api_key: str) -> tuple[list[MacroIndicator], list[EventItem]]:
    if not finnhub_api_key:
        return [], []

    now = datetime.now(timezone.utc)
    qs = urlencode(
        {
            "from": (now - timedelta(days=1)).strftime("%Y-%m-%d"),
            "to": now.strftime("%Y-%m-%d"),
            "token": finnhub_api_key,
        }
    )
    data = _http_get_json(f"{FINNHUB_ECON_CAL_URL}?{qs}")
    cal_items = data.get("economicCalendar", [])

    indicators: list[MacroIndicator] = []
    events: list[EventItem] = []

    for item in cal_items:
        if str(item.get("country", "")).upper() != "US":
            continue
        ev_name = str(item.get("event", "")).strip()
        if not ev_name or not any(k in ev_name.lower() for k in KEY_CALENDAR_KEYWORDS):
            continue

        actual = item.get("actual")
        if actual is None or actual == "":
            continue

        estimate = item.get("estimate")
        prev = item.get("prev")
        unit = str(item.get("unit", "") or "")
        ev_time = str(item.get("time") or now.isoformat())
        category = _categorize_calendar_event(ev_name)
        series_id = f"CAL_{category.upper()}_{ev_name[:24].upper().replace(' ', '_')}"

        ind = MacroIndicator(
            series_id=series_id,
            name_ko=ev_name,
            category=category,
            value=float(actual),
            prev_value=float(prev) if prev not in (None, "") else None,
            estimate=float(estimate) if estimate not in (None, "") else None,
            unit=unit,
            observation_date=ev_time[:10],
            source="finnhub_calendar",
        )
        indicators.append(ind)

        est_str = f"예상 {estimate}{unit}" if estimate not in (None, "") else "예상치 없음"
        prev_str = f"직전 {prev}{unit}" if prev not in (None, "") else "직전치 없음"
        headline = f"[US MACRO] {ev_name}: 실제 {actual}{unit} ({est_str}, {prev_str})"
        summary = (
            f"미국 거시경제 공식 지표 발표 - 카테고리: {category}, "
            f"지표명: {ev_name}, 실제: {actual}{unit}, {est_str}, {prev_str}"
        )
        events.append(
            EventItem(
                source="macro_calendar",
                external_id=f"{ev_name}|{ev_time}|{actual}",
                ticker="MACRO",
                headline=headline,
                summary=summary,
                url="https://finnhub.io",
                published_at=ev_time,
            )
        )

    return indicators, events


def indicators_to_events(indicators: list[MacroIndicator]) -> list[EventItem]:
    events: list[EventItem] = []
    for ind in indicators:
        if ind.prev_value is None or ind.prev_value == 0:
            continue
        diff = ind.value - ind.prev_value
        pct = (diff / abs(ind.prev_value)) * 100.0
        headline = (
            f"[US FRED] {ind.name_ko}: {ind.value}{ind.unit} "
            f"(직전 {ind.prev_value}{ind.unit}, 변동 {diff:+.2f} / {pct:+.2f}%)"
        )
        events.append(
            EventItem(
                source="fred_macro",
                external_id=f"{ind.series_id}|{ind.observation_date}",
                ticker="MACRO",
                headline=headline,
                summary=f"FRED 공식 데이터 기준일 {ind.observation_date} - {headline}",
                url=f"https://fred.stlouisfed.org/series/{ind.series_id}",
                published_at=f"{ind.observation_date}T13:30:00+00:00",
            )
        )
    return events
