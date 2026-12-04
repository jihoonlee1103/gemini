"""로컬 Ollama LLM 분석기 (RTX 5070 등 로컬 GPU 실행, API 비용 0원)."""

import json
import re
from urllib.request import Request, urlopen

from src.models import AnalysisResult, EventItem

SYSTEM_PROMPT = """당신은 미국 주식 Event-Driven 트레이딩 전문 애널리스트입니다.
입력된 영문 공시 또는 속보 뉴스를 분석해 반드시 아래 JSON 스키마만 출력하세요.

{
  "ticker": "미국 상장 티커 대문자 (불확실하면 빈 문자열)",
  "event_type": "earnings | fda | contract | mna | offering | lawsuit | macro | other",
  "sentiment": -1.0에서 1.0 사이 실수 (-1 강한 악재, 0 중립, +1 강한 호재),
  "impact_score": 1에서 10 사이 정수 (단기 주가 파급력),
  "confidence": 0.0에서 1.0 사이 실수,
  "summary_ko": "투자자 관점 한국어 핵심 요약 1~2문장"
}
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
        model_name=f"ollama:{model}",
    )
