"""백오피스 AI 분석 백엔드 라우터 (로컬 Ollama / FinBERT / Hybrid / Gemini / Rule 폴백)."""

from config.settings import Settings
from src.back_office.analyzer.finbert_scorer import analyze_with_finbert
from src.back_office.analyzer.gemini_scorer import (
    _heuristic_fallback,
    analyze_event as analyze_with_gemini,
)
from src.back_office.analyzer.local_ollama import analyze_with_ollama
from src.models import AnalysisResult, EventItem


def run_analysis(event: EventItem, settings: Settings, force_rule: bool = False) -> AnalysisResult:
    if force_rule or settings.ai_backend == "rule":
        return _heuristic_fallback(event)

    backend = settings.ai_backend

    if backend == "ollama":
        try:
            return analyze_with_ollama(
                event,
                base_url=settings.ollama_base_url,
                model=settings.ollama_model,
            )
        except Exception as exc:
            print(f"[백오피스 경고] 로컬 Ollama 호출 실패 -> 규칙 폴백 전환: {exc}")
            return _heuristic_fallback(event)

    if backend == "finbert":
        try:
            return analyze_with_finbert(event, model_name=settings.finbert_model)
        except Exception as exc:
            print(f"[백오피스 경고] FinBERT 실행 실패 -> 규칙 폴백 전환: {exc}")
            return _heuristic_fallback(event)

    if backend == "hybrid":
        try:
            first_pass = analyze_with_finbert(event, model_name=settings.finbert_model)
            if abs(first_pass.sentiment) < settings.hybrid_finbert_threshold:
                return first_pass
            return analyze_with_ollama(
                event,
                base_url=settings.ollama_base_url,
                model=settings.ollama_model,
            )
        except Exception as exc:
            print(f"[백오피스 경고] 하이브리드 분석 실패 -> 규칙 폴백 전환: {exc}")
            return _heuristic_fallback(event)

    if backend == "gemini":
        return analyze_with_gemini(event, settings.gemini_api_key, settings.gemini_model)

    return _heuristic_fallback(event)
