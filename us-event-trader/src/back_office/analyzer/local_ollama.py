"""로컬 Ollama LLM 분석기 (RTX 5070, API 비용 0원)."""

import json
import re
from urllib.request import Request, urlopen

from src.models import AnalysisResult, EventItem, TickerImpact

SYSTEM_PROMPT = """당신은 미국 주식 Event-Driven 및 거시경제(Macro) 전문 퀀트 애널리스트입니다.
입력된 공시·기업 뉴스·미국 거시경제 지표(연준 FOMC, 실업급여청구건수, CPI/PCE 물가, 주택판매, S&P Global PMI 등)를
분석해 반드시 아래 JSON 객체만 출력하세요.

{
  "macro_regime_signal": "RISK_ON | NEUTRAL | RISK_OFF",
  "summary_ko": "투자자 관점 한국어 핵심 요약 1~2문장",
  "confidence": 0.0~1.0 실수,
  "impacts": [
    {
      "ticker": "미국 상장 티커 대문자 (비상장이면 회사 영문 대문자 약칭, 예: SPACEX)",
      "company_name": "기업명 또는 ETF명",
      "is_listed": true 또는 false (미국 증시 상장 주식/ETF면 true, SpaceX·OpenAI 같은 비상장 기업이면 반드시 false),
      "event_type": "earnings | fda | contract | mna | offering | lawsuit | executive | macro | other",
      "sentiment": -1.0~1.0 실수 (-1 강한 악재, +1 강한 호재),
      "impact_score": 1~10 정수,
      "direction": "BUY | SELL | WATCH",
      "reason_ko": "해당 종목이 호재/악재인 핵심 이유 1문장"
    }
  ]
}

규칙:
- 한 뉴스에 여러 기업이 얽혀 있으면(예: A사 CEO 퇴임 후 B사 이직) impacts 배열에 모두 분리해 담으세요.
- SpaceX, OpenAI, Stripe 등 비상장사는 반드시 is_listed=false, direction="WATCH"로 표시하세요.
- 미국 거시지표(연준 금리, CPI/PCE, 실업급여, 주택판매, S&P Global PMI)는 시장 전체 방향(macro_regime_signal)을 판단하고 필요 시 대표 ETF(QQQ, SPY, TLT 등)를 impacts에 포함하세요.
"""


def _extract_json_block(text: str) -> dict:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"Ollama JSON 응답 파싱 실패: {text[:200]}")
    return json.loads(cleaned[start : end + 1])


def parse_structured_analysis(
    event: EventItem,
    parsed: dict,
    model_name: str,
) -> AnalysisResult:
    raw_impacts = parsed.get("impacts") or []
    impacts: list[TickerImpact] = []

    for item in raw_impacts:
        if not isinstance(item, dict):
            continue
        ticker = str(item.get("ticker", "")).strip().upper()
        if not ticker:
            continue
        is_listed = bool(item.get("is_listed", True))
        sentiment = max(-1.0, min(1.0, float(item.get("sentiment", 0.0))))
        impact_score = max(1, min(10, int(item.get("impact_score", 1))))
        direction = str(item.get("direction", "WATCH")).strip().upper()
        if not is_listed:
            direction = "WATCH"
        elif direction not in {"BUY", "SELL", "WATCH"}:
            direction = "BUY" if sentiment >= 0.6 else ("SELL" if sentiment <= -0.6 else "WATCH")

        impacts.append(
            TickerImpact(
                ticker=ticker,
                company_name=str(item.get("company_name") or ticker).strip(),
                is_listed=is_listed,
                event_type=str(item.get("event_type", "other")).strip().lower(),
                sentiment=sentiment,
                impact_score=impact_score,
                direction=direction,
                reason_ko=str(item.get("reason_ko", "")).strip(),
            )
        )

    if not impacts and (parsed.get("ticker") or event.ticker):
        ticker = str(parsed.get("ticker") or event.ticker).strip().upper()
        sent = max(-1.0, min(1.0, float(parsed.get("sentiment", 0.0))))
        imp = max(1, min(10, int(parsed.get("impact_score", 1))))
        impacts.append(
            TickerImpact(
                ticker=ticker,
                company_name=ticker,
                is_listed=True,
                event_type=str(parsed.get("event_type", "other")).strip().lower(),
                sentiment=sent,
                impact_score=imp,
                direction="BUY" if sent >= 0.6 else ("SELL" if sent <= -0.6 else "WATCH"),
                reason_ko=str(parsed.get("summary_ko", "")).strip(),
            )
        )

    primary = max(impacts, key=lambda x: x.impact_score) if impacts else None
    regime = str(parsed.get("macro_regime_signal", "NEUTRAL")).strip().upper()
    if regime not in {"RISK_ON", "NEUTRAL", "RISK_OFF"}:
        regime = "NEUTRAL"

    return AnalysisResult(
        event_dedup_key=event.dedup_key,
        ticker=primary.ticker if primary else event.ticker.upper(),
        event_type=primary.event_type if primary else "other",
        sentiment=primary.sentiment if primary else 0.0,
        impact_score=primary.impact_score if primary else 1,
        confidence=max(0.0, min(1.0, float(parsed.get("confidence", 0.6)))),
        summary_ko=str(parsed.get("summary_ko", "")).strip(),
        model_name=model_name,
        impacts=tuple(impacts),
        macro_regime_signal=regime,
    )


def analyze_with_ollama(
    event: EventItem,
    base_url: str = "http://localhost:11434",
    model: str = "qwen2.5:14b",
    timeout: int = 45,
) -> AnalysisResult:
    user_prompt = (
        f"[출처] {event.source}\n"
        f"[기존 티커] {event.ticker or '미상'}\n"
        f"[제목] {event.headline}\n"
        f"[요약] {event.summary or '(요약 없음)'}"
    )

    payload = {
        "model": model,
        "format": "json",
        "stream": False,
        "options": {"temperature": 0.1},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }

    url = f"{base_url.rstrip('/')}/api/chat"
    req = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=timeout) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    content = raw.get("message", {}).get("content", "")
    parsed = _extract_json_block(content)
    return parse_structured_analysis(event, parsed, model_name=f"ollama:{model}")
