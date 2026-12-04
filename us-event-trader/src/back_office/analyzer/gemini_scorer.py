"""Gemini API 분석기 + 오프라인 다중종목/비상장/매크로 지원 규칙 폴백."""

import json
from urllib.request import Request, urlopen

from src.back_office.analyzer.local_ollama import (
    SYSTEM_PROMPT,
    _extract_json_block,
    parse_structured_analysis,
)
from src.models import AnalysisResult, EventItem, TickerImpact

GEMINI_ENDPOINT_TEMPLATE = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
)

UNLISTED_COMPANIES = {
    "spacex": ("SPACEX", "SpaceX"),
    "스페이스x": ("SPACEX", "SpaceX"),
    "openai": ("OPENAI", "OpenAI"),
    "오픈ai": ("OPENAI", "OpenAI"),
    "stripe": ("STRIPE", "Stripe"),
    "anthropic": ("ANTHROPIC", "Anthropic"),
}


def _heuristic_fallback(event: EventItem) -> AnalysisResult:
    text = f"{event.headline} {event.summary}".lower()
    impacts: list[TickerImpact] = []
    macro_signal = "NEUTRAL"

    is_macro = event.source in {"fred_macro", "macro_calendar"} or any(
        k in text for k in ("cpi", "pce", "fomc", "fed", "jobless claims", "실업급여", "s&p global", "pmi", "주택판매", "home sales")
    )
    if is_macro:
        if any(k in text for k in ("hotter than expected", "above expectations", "surge", "spike", "contraction", "위축", "급등", "쇼크")):
            macro_signal = "RISK_OFF"
            impacts.append(
                TickerImpact(
                    ticker="QQQ",
                    company_name="Invesco QQQ Trust",
                    is_listed=True,
                    event_type="macro",
                    sentiment=-0.75,
                    impact_score=9,
                    direction="SELL",
                    reason_ko="미국 거시지표 악화(물가 쇼크/고용 둔화/PMI 위축)로 RISK_OFF 전환",
                )
            )
            return AnalysisResult(
                event_dedup_key=event.dedup_key,
                ticker="QQQ",
                event_type="macro",
                sentiment=-0.75,
                impact_score=9,
                confidence=0.75,
                summary_ko=f"[거시지표 RISK_OFF] {event.headline[:120]}",
                model_name="rule-fallback",
                impacts=tuple(impacts),
                macro_regime_signal=macro_signal,
            )
        if any(k in text for k in ("cooler than expected", "below expectations", "rate cut", "expansion", "완화", "인하", "확장")):
            macro_signal = "RISK_ON"
            impacts.append(
                TickerImpact(
                    ticker="QQQ",
                    company_name="Invesco QQQ Trust",
                    is_listed=True,
                    event_type="macro",
                    sentiment=0.75,
                    impact_score=8,
                    direction="BUY",
                    reason_ko="미국 거시지표 우호적(물가 둔화/금리 인하/PMI 확장)으로 RISK_ON 전환",
                )
            )
            return AnalysisResult(
                event_dedup_key=event.dedup_key,
                ticker="QQQ",
                event_type="macro",
                sentiment=0.75,
                impact_score=8,
                confidence=0.75,
                summary_ko=f"[거시지표 RISK_ON] {event.headline[:120]}",
                model_name="rule-fallback",
                impacts=tuple(impacts),
                macro_regime_signal=macro_signal,
            )

    if any(k in text for k in ("steps down", "resigns", "leaves", "퇴임", "사임")) and any(
        k in text for k in ("ceo", "젠슨황", "jensen")
    ):
        base_ticker = event.ticker.upper() or ("NVDA" if ("nvidia" in text or "엔비디아" in text) else "")
        if base_ticker:
            impacts.append(
                TickerImpact(
                    ticker=base_ticker,
                    company_name=base_ticker,
                    is_listed=True,
                    event_type="executive",
                    sentiment=-0.90,
                    impact_score=10,
                    direction="SELL",
                    reason_ko="핵심 CEO 이탈로 인한 중대 경영 리스크 악재",
                )
            )
        for kw, (code, cname) in UNLISTED_COMPANIES.items():
            if kw in text:
                impacts.append(
                    TickerImpact(
                        ticker=code,
                        company_name=cname,
                        is_listed=False,
                        event_type="executive",
                        sentiment=0.85,
                        impact_score=9,
                        direction="WATCH",
                        reason_ko=f"{cname} 핵심 경영진 합류 호재이나 비상장 기업으로 직접 매수 불가",
                    )
                )
        if impacts:
            primary = impacts[0]
            return AnalysisResult(
                event_dedup_key=event.dedup_key,
                ticker=primary.ticker,
                event_type="executive",
                sentiment=primary.sentiment,
                impact_score=primary.impact_score,
                confidence=0.80,
                summary_ko=f"[다중종목 복합이벤트] {event.headline[:120]}",
                model_name="rule-fallback",
                impacts=tuple(impacts),
                macro_regime_signal="NEUTRAL",
            )

    rules = [
        ("fda approv", "fda", 0.85, 9, "BUY"),
        ("beats estimates", "earnings", 0.75, 8, "BUY"),
        ("raises guidance", "earnings", 0.80, 8, "BUY"),
        ("billion contract", "contract", 0.80, 9, "BUY"),
        ("acquisition", "mna", 0.65, 8, "BUY"),
        ("partnership", "contract", 0.55, 7, "WATCH"),
        ("sec investigation", "lawsuit", -0.85, 9, "SELL"),
        ("public offering", "offering", -0.70, 8, "SELL"),
        ("misses estimates", "earnings", -0.75, 8, "SELL"),
        ("lowers guidance", "earnings", -0.80, 8, "SELL"),
        ("recall", "other", -0.65, 7, "SELL"),
    ]
    ticker = event.ticker.upper()
    for kw, ev_type, sent, impact, direction in rules:
        if kw in text:
            imp = TickerImpact(
                ticker=ticker,
                company_name=ticker or "미상",
                is_listed=True,
                event_type=ev_type,
                sentiment=sent,
                impact_score=impact,
                direction=direction,
                reason_ko=f"'{kw}' 핵심 이벤트 감지",
            )
            return AnalysisResult(
                event_dedup_key=event.dedup_key,
                ticker=ticker,
                event_type=ev_type,
                sentiment=sent,
                impact_score=impact,
                confidence=0.65,
                summary_ko=f"[규칙 폴백 분석] '{kw}' 키워드 감지: {event.headline[:100]}",
                model_name="rule-fallback",
                impacts=(imp,) if ticker else (),
                macro_regime_signal="NEUTRAL",
            )

    return AnalysisResult(
        event_dedup_key=event.dedup_key,
        ticker=ticker,
        event_type="other",
        sentiment=0.0,
        impact_score=3,
        confidence=0.40,
        summary_ko=f"[규칙 폴백 분석] 특이 키워드 미감지: {event.headline[:100]}",
        model_name="rule-fallback",
        impacts=(),
        macro_regime_signal="NEUTRAL",
    )


def analyze_event(
    event: EventItem,
    api_key: str,
    model: str = "gemini-2.5-flash",
) -> AnalysisResult:
    if not api_key:
        return _heuristic_fallback(event)

    prompt = (
        f"{SYSTEM_PROMPT}\n\n"
        f"[출처] {event.source}\n"
        f"[기존 티커] {event.ticker or '미상'}\n"
        f"[제목] {event.headline}\n"
        f"[요약] {event.summary or '(요약 없음)'}"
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
    return parse_structured_analysis(event, parsed, model_name=model)
