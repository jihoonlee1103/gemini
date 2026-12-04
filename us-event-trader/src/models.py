from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib


@dataclass(frozen=True)
class EventItem:
    source: str
    external_id: str
    ticker: str
    headline: str
    summary: str
    url: str
    published_at: str
    collected_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    @property
    def dedup_key(self) -> str:
        raw = f"{self.source}|{self.external_id}|{self.headline.strip().lower()}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


@dataclass(frozen=True)
class TickerImpact:
    ticker: str
    company_name: str
    is_listed: bool
    event_type: str
    sentiment: float
    impact_score: int
    direction: str
    reason_ko: str


@dataclass(frozen=True)
class AnalysisResult:
    event_dedup_key: str
    ticker: str
    event_type: str
    sentiment: float
    impact_score: int
    confidence: float
    summary_ko: str
    model_name: str
    impacts: tuple[TickerImpact, ...] = field(default_factory=tuple)
    macro_regime_signal: str = "NEUTRAL"
    analyzed_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


@dataclass(frozen=True)
class MacroIndicator:
    series_id: str
    name_ko: str
    category: str
    value: float
    prev_value: float | None
    estimate: float | None
    unit: str
    observation_date: str
    source: str
    collected_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


@dataclass(frozen=True)
class TradeDecision:
    should_trade: bool
    action: str
    ticker: str
    order_usd: float
    reason: str
    event_type: str = "other"


@dataclass(frozen=True)
class OrderResult:
    status: str
    ticker: str
    side: str
    quantity: int
    price_usd: float
    order_no: str
    message: str
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
