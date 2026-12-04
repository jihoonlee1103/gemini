from dataclasses import dataclass, field
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Settings:
    dry_run: bool = True
    approval_mode: str = "manual"
    poll_interval_seconds: int = 60

    sec_user_agent: str = "USEventTrader contact@example.com"
    finnhub_api_key: str = ""
    fred_api_key: str = ""

    ai_backend: str = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:14b"
    finbert_model: str = "ProsusAI/finbert"
    hybrid_finbert_threshold: float = 0.45

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    kis_mode: str = "paper"
    kis_app_key: str = ""
    kis_app_secret: str = ""
    kis_account_no: str = ""
    kis_account_prdt_cd: str = "01"

    min_impact_score: int = 8
    min_sentiment_score: float = 0.6
    sell_bad_news_impact: int = 8
    sell_bad_news_sentiment: float = -0.6
    risk_off_size_multiplier: float = 0.5
    risk_off_extra_impact: int = 1
    max_order_usd: float = 500.0
    max_ticker_exposure_usd: float = 1000.0
    max_daily_orders: int = 5
    daily_loss_limit_usd: float = 200.0
    ticker_cooldown_minutes: int = 180
    watchlist_tickers: tuple[str, ...] = field(default_factory=tuple)

    db_path: Path = PROJECT_ROOT / "data" / "events.db"

    @classmethod
    def load(cls, env_file: Path | None = None) -> "Settings":
        _load_dotenv(env_file or (PROJECT_ROOT / ".env"))
        watchlist_raw = os.getenv("WATCHLIST_TICKERS", "").strip()
        watchlist = tuple(
            t.strip().upper() for t in watchlist_raw.split(",") if t.strip()
        )
        return cls(
            dry_run=_env_bool("DRY_RUN", True),
            approval_mode=os.getenv("APPROVAL_MODE", "manual").strip().lower(),
            poll_interval_seconds=int(os.getenv("POLL_INTERVAL_SECONDS", "60")),
            sec_user_agent=os.getenv("SEC_USER_AGENT", "USEventTrader contact@example.com"),
            finnhub_api_key=os.getenv("FINNHUB_API_KEY", "").strip(),
            fred_api_key=os.getenv("FRED_API_KEY", "").strip(),
            ai_backend=os.getenv("AI_BACKEND", "ollama").strip().lower(),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip(),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5:14b").strip(),
            finbert_model=os.getenv("FINBERT_MODEL", "ProsusAI/finbert").strip(),
            hybrid_finbert_threshold=float(os.getenv("HYBRID_FINBERT_THRESHOLD", "0.45")),
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
            kis_mode=os.getenv("KIS_MODE", "paper").strip().lower(),
            kis_app_key=os.getenv("KIS_APP_KEY", "").strip(),
            kis_app_secret=os.getenv("KIS_APP_SECRET", "").strip(),
            kis_account_no=os.getenv("KIS_ACCOUNT_NO", "").strip(),
            kis_account_prdt_cd=os.getenv("KIS_ACCOUNT_PRDT_CD", "01").strip(),
            min_impact_score=int(os.getenv("MIN_IMPACT_SCORE", "8")),
            min_sentiment_score=float(os.getenv("MIN_SENTIMENT_SCORE", "0.6")),
            sell_bad_news_impact=int(os.getenv("SELL_BAD_NEWS_IMPACT", "8")),
            sell_bad_news_sentiment=float(os.getenv("SELL_BAD_NEWS_SENTIMENT", "-0.6")),
            risk_off_size_multiplier=float(os.getenv("RISK_OFF_SIZE_MULTIPLIER", "0.5")),
            risk_off_extra_impact=int(os.getenv("RISK_OFF_EXTRA_IMPACT", "1")),
            max_order_usd=float(os.getenv("MAX_ORDER_USD", "500")),
            max_ticker_exposure_usd=float(os.getenv("MAX_TICKER_EXPOSURE_USD", "1000")),
            max_daily_orders=int(os.getenv("MAX_DAILY_ORDERS", "5")),
            daily_loss_limit_usd=float(os.getenv("DAILY_LOSS_LIMIT_USD", "200")),
            ticker_cooldown_minutes=int(os.getenv("TICKER_COOLDOWN_MINUTES", "180")),
            watchlist_tickers=watchlist,
        )
