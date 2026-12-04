from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib


@dataclass(frozen=True)
class EventItem:
    source: str          # 예: "sec_edgar", "finnhub", "demo"
    external_id: str     # 소스별 고유 ID
    ticker: str          # 미국 주식 티커
    headline: str        # 제목 / 공시명
    summary: str         # 본문 요약
    url: str             # 원문 링크
    published_at: str    # ISO-8601 UTC 문자열
    collected_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    @property
    def dedup_key(self) -> str:
        raw = f"{self.source}|{self.external_id}|{self.headline.strip().lower()}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


@dataclass(frozen=True)
class AnalysisResult:
    event_dedup_key: str
    ticker: str
    event_type: str      # earnings, fda, contract, mna, offering, lawsuit, macro, other
    sentiment: float     # -1.0 (강한 악재) ~ +1.0 (강한 호재)
    impact_score: int    # 1 ~ 10
    confidence: float    # 0.0 ~ 1.0
    summary_ko: str      # 한국어 핵심 요약
    model_name: str
    analyzed_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


@dataclass(frozen=True)
class TradeDecision:
    should_trade: bool
    action: str          # "BUY", "SELL", "HOLD", "SKIP"
    ticker: str
    order_usd: float
    reason: str
    event_type: str = "other"


@dataclass(frozen=True)
class OrderResult:
    status: str          # "DRY_RUN", "SUBMITTED", "FAILED"
    ticker: str
    side: str            # "BUY" | "SELL"
    quantity: int
    price_usd: float
    order_no: str
    message: str
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
