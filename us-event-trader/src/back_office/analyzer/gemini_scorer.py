"""Gemini API 기반 미국주식 이벤트 분석기 (+키 없을 때 규칙 기반 폴백)."""

import json
import re
from urllib.request import Request, urlopen

from src.models import AnalysisResult, EventItem

GEMINI_ENDPOINT_TEMPLATE = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
)

PROMPT_TEMPLATE = """당신은 미국 주식 Event-Driven 트레이딩 전문 애널리스트입니다.
아래 공시 또는 속보 뉴스를 분석해 반드시 JSON 객체만 출력하세요.

[입력 이벤트]
- 출처: {source}
- 기존 티커: {ticker}
- 제목: {headline}
- 요약: {summary}

[출력 JSON 스키마]
{{
  "ticker": "미국 상장 티커 대문자 (확실하지 않으면 빈 문자열)",
  "event_type": "earnings | fda | contract | mna | offering | lawsuit | macro | other",
  "sentiment": -1.0에서 1.0 사이 실수 (-1 강한 악재, 0 중립, +1 강한 호재),
  "impact_score": 1에서 10 사이 정수 (단기 주가 파급력),
  "confidence": 0.0에서 1.0 사이 실수,
  "summary_ko": "투자자 관점 한국어 핵심 요약 1~2문장"
}}
"""


def _extract_json_block(text: str) -> dict:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"JSON 응답을 파싱할 수 없습니다: {text[:200]}")
    return json.loads(cleaned[start : end + 1])


def _heuristic_fallback(event: EventItem) -> AnalysisResult:
    text = f"{event.headline} {event.summary}".lower()

    positive_rules = [
        ("fda approv", "fda", 0.85, 9),
        ("beats estimates", "earnings", 0.75, 8),
        ("raises guidance", "earnings", 0.80, 8),
        ("billion contract", "contract", 0.80, 9),
        ("acquisition", "mna", 0.65, 8),
        ("partnership", "contract", 0.55, 7),
    ]
    negative_rules = [
        ("sec investigation", "lawsuit", -0.85, 9),
        ("public offering", "offering", -0.70, 8),
        ("misses estimates", "earnings", -0.75, 8),
        ("lowers guidance", "earnings", -0.80, 8),
        ("recall", "other", -0.65, 7),
    ]

    for kw, ev_type, sent, impact in positive_rules + negative_rules:
        if kw in text:
            return AnalysisResult(
                event_dedup_key=event.dedup_key,
                ticker=event.ticker.upper(),
                event_type=ev_type,
                sentiment=sent,
                impact_score=impact,
                confidence=0.65,
                summary_ko=f"[규칙 폴백 분석] '{kw}' 키워드 감지: {event.headline[:100]}",
                model_name="rule-fallback",
            )

    return AnalysisResult(
        event_dedup_key=event.dedup_key,
        ticker=event.ticker.upper(),
        event_type="other",
        sentiment=0.0,
        impact_score=3,
        confidence=0.40,
        summary_ko=f"[규칙 폴백 분석] 특이 키워드 미감지: {event.headline[:100]}",
        model_name="rule-fallback",
    )


def analyze_event(
    event: EventItem,
    api_key: str,
    model: str = "gemini-2.5-flash",
) -> AnalysisResult:
    if not api_key:
        return _heuristic_fallback(event)

    prompt = PROMPT_TEMPLATE.format(
        source=event.source,
        ticker=event.ticker or "미상",
        headline=event.headline,
        summary=event.summary or "(요약 없음)",
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    url = GEMINI_ENDPOINT_TEMPLATE.format(model=model, api_key=api_key)
    req = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=25) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    text = raw["candidates"][0]["content"]["parts"][0]["text"]
    parsed = _extract_json_block(text)

    ticker = str(parsed.get("ticker") or event.ticker or "").strip().upper()
    sentiment = max(-1.0, min(1.0, float(parsed.get("sentiment", 0.0))))
    impact_score = max(1, min(10, int(parsed.get("impact_score", 1))))
    confidence = max(0.0, min(1.0, float(parsed.get("confidence", 0.5))))

    return AnalysisResult(
        event_dedup_key=event.dedup_key,
        ticker=ticker,
        event_type=str(parsed.get("event_type", "other")).strip().lower(),
        sentiment=sentiment,
        impact_score=impact_score,
        confidence=confidence,
        summary_ko=str(parsed.get("summary_ko", "")).strip(),
        model_name=model,
    )
