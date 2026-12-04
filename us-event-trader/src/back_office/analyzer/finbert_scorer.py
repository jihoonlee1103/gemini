"""로컬 FinBERT 금융 감성 분석기 (ProsusAI/finbert, RTX 5070에서 수십 ms 초고속 실행)."""

from functools import lru_cache

from src.models import AnalysisResult, EventItem


@lru_cache(maxsize=1)
def _load_finbert_pipeline(model_name: str = "ProsusAI/finbert"):
    try:
        import torch
        from transformers import pipeline
    except ImportError as exc:
        raise RuntimeError(
            "FinBERT를 사용하려면 'pip install torch transformers' 설치가 필요합니다."
        ) from exc

    device = 0 if torch.cuda.is_available() else -1
    return pipeline(
        "sentiment-analysis",
        model=model_name,
        tokenizer=model_name,
        device=device,
        truncation=True,
        max_length=512,
    )


def analyze_with_finbert(
    event: EventItem,
    model_name: str = "ProsusAI/finbert",
) -> AnalysisResult:
    clf = _load_finbert_pipeline(model_name)
    text = f"{event.headline}. {event.summary}".strip()
    result = clf(text)[0]

    label = str(result.get("label", "neutral")).lower()
    score = float(result.get("score", 0.5))

    if label == "positive":
        sentiment = score
    elif label == "negative":
        sentiment = -score
    else:
        sentiment = 0.0

    impact_score = max(1, min(10, round(abs(sentiment) * 10))) if label != "neutral" else 3

    return AnalysisResult(
        event_dedup_key=event.dedup_key,
        ticker=event.ticker.upper(),
        event_type="other",
        sentiment=round(sentiment, 4),
        impact_score=impact_score,
        confidence=round(score, 4),
        summary_ko=f"[FinBERT:{label} {score:.2f}] {event.headline[:120]}",
        model_name=f"finbert:{model_name}",
    )
