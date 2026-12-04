"""백오피스 SQLite 원장 (이벤트 · AI 분석 · 모의주문 · 관리자 결재함 · 시스템 상태 · 매크로 지표)."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from typing import Iterator

from src.models import AnalysisResult, EventItem, MacroIndicator, OrderResult, TradeDecision


class EventStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS events (
                    dedup_key TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    ticker TEXT,
                    headline TEXT NOT NULL,
                    summary TEXT,
                    url TEXT,
                    published_at TEXT NOT NULL,
                    collected_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS analyses (
                    event_dedup_key TEXT PRIMARY KEY,
                    ticker TEXT,
                    event_type TEXT NOT NULL,
                    sentiment REAL NOT NULL,
                    impact_score INTEGER NOT NULL,
                    confidence REAL NOT NULL,
                    summary_ko TEXT,
                    model_name TEXT NOT NULL,
                    analyzed_at TEXT NOT NULL,
                    FOREIGN KEY (event_dedup_key) REFERENCES events(dedup_key)
                );

                CREATE TABLE IF NOT EXISTS paper_orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_dedup_key TEXT NOT NULL,
                    ticker TEXT NOT NULL,
                    event_type TEXT NOT NULL DEFAULT 'other',
                    side TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    price_usd REAL NOT NULL,
                    order_usd REAL NOT NULL,
                    status TEXT NOT NULL,
                    order_no TEXT,
                    message TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pending_approvals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_dedup_key TEXT NOT NULL,
                    ticker TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    action TEXT NOT NULL,
                    order_usd REAL NOT NULL,
                    reason TEXT NOT NULL,
                    summary_ko TEXT,
                    status TEXT NOT NULL DEFAULT 'PENDING',
                    created_at TEXT NOT NULL,
                    resolved_at TEXT,
                    resolved_note TEXT
                );

                CREATE TABLE IF NOT EXISTS system_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS daily_pnl (
                    trade_date TEXT PRIMARY KEY,
                    realized_pnl_usd REAL NOT NULL DEFAULT 0.0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS event_outcomes (
                    event_dedup_key TEXT PRIMARY KEY,
                    ticker TEXT NOT NULL,
                    entry_price_usd REAL NOT NULL,
                    ret_5m REAL,
                    ret_1h REAL,
                    ret_1d REAL,
                    label_up INTEGER,
                    recorded_at TEXT NOT NULL,
                    FOREIGN KEY (event_dedup_key) REFERENCES events(dedup_key)
                );

                CREATE TABLE IF NOT EXISTS macro_snapshots (
                    series_id TEXT PRIMARY KEY,
                    name_ko TEXT NOT NULL,
                    category TEXT NOT NULL,
                    value REAL NOT NULL,
                    prev_value REAL,
                    estimate REAL,
                    unit TEXT,
                    observation_date TEXT NOT NULL,
                    source TEXT NOT NULL,
                    collected_at TEXT NOT NULL
                );
                """
            )

    def exists_event(self, dedup_key: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM events WHERE dedup_key = ?", (dedup_key,)
            ).fetchone()
            return row is not None

    def save_event(self, event: EventItem) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO events
                (dedup_key, source, external_id, ticker, headline, summary, url, published_at, collected_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.dedup_key,
                    event.source,
                    event.external_id,
                    event.ticker,
                    event.headline,
                    event.summary,
                    event.url,
                    event.published_at,
                    event.collected_at,
                ),
            )

    def save_analysis(self, analysis: AnalysisResult) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO analyses
                (event_dedup_key, ticker, event_type, sentiment, impact_score, confidence, summary_ko, model_name, analyzed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    analysis.event_dedup_key,
                    analysis.ticker,
                    analysis.event_type,
                    analysis.sentiment,
                    analysis.impact_score,
                    analysis.confidence,
                    analysis.summary_ko,
                    analysis.model_name,
                    analysis.analyzed_at,
                ),
            )

    def save_order(
        self,
        event_dedup_key: str,
        order: OrderResult,
        order_usd: float,
        event_type: str = "other",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO paper_orders
                (event_dedup_key, ticker, event_type, side, quantity, price_usd, order_usd, status, order_no, message, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_dedup_key,
                    order.ticker.upper(),
                    event_type.lower(),
                    order.side.upper(),
                    order.quantity,
                    order.price_usd,
                    order_usd,
                    order.status,
                    order.order_no,
                    order.message,
                    order.created_at,
                ),
            )

    def count_today_orders(self) -> int:
        today_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM paper_orders
                WHERE created_at LIKE ? AND status IN ('SUBMITTED', 'DRY_RUN')
                """,
                (f"{today_prefix}%",),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def is_event_type_in_cooldown(
        self,
        ticker: str,
        event_type: str,
        cooldown_minutes: int,
    ) -> bool:
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=cooldown_minutes)).isoformat()
        ticker_u = ticker.upper()
        ev_l = event_type.lower()
        with self._connect() as conn:
            order_row = conn.execute(
                """
                SELECT 1
                FROM paper_orders
                WHERE ticker = ? AND event_type = ? AND side = 'BUY'
                  AND created_at >= ? AND status IN ('SUBMITTED', 'DRY_RUN')
                LIMIT 1
                """,
                (ticker_u, ev_l, cutoff),
            ).fetchone()
            if order_row is not None:
                return True

            pending_row = conn.execute(
                """
                SELECT 1
                FROM pending_approvals
                WHERE ticker = ? AND event_type = ? AND action = 'BUY'
                  AND created_at >= ? AND status = 'PENDING'
                LIMIT 1
                """,
                (ticker_u, ev_l, cutoff),
            ).fetchone()
            return pending_row is not None

    def get_ticker_net_exposure_usd(self, ticker: str) -> float:
        ticker_u = ticker.upper()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN side = 'BUY' THEN order_usd ELSE 0 END), 0) -
                    COALESCE(SUM(CASE WHEN side = 'SELL' THEN order_usd ELSE 0 END), 0) AS net_usd
                FROM paper_orders
                WHERE ticker = ? AND status IN ('SUBMITTED', 'DRY_RUN')
                """,
                (ticker_u,),
            ).fetchone()
            executed = max(0.0, float(row["net_usd"]) if row else 0.0)

            p_row = conn.execute(
                """
                SELECT COALESCE(SUM(order_usd), 0) AS pending_usd
                FROM pending_approvals
                WHERE ticker = ? AND action = 'BUY' AND status = 'PENDING'
                """,
                (ticker_u,),
            ).fetchone()
            pending = float(p_row["pending_usd"]) if p_row else 0.0
            return executed + pending

    def get_today_realized_pnl(self) -> float:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT realized_pnl_usd FROM daily_pnl WHERE trade_date = ?",
                (today,),
            ).fetchone()
            return float(row["realized_pnl_usd"]) if row else 0.0

    def create_approval_request(
        self,
        event_dedup_key: str,
        decision: TradeDecision,
        summary_ko: str,
    ) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO pending_approvals
                (event_dedup_key, ticker, event_type, action, order_usd, reason, summary_ko, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
                """,
                (
                    event_dedup_key,
                    decision.ticker.upper(),
                    decision.event_type.lower(),
                    decision.action.upper(),
                    decision.order_usd,
                    decision.reason,
                    summary_ko,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def list_pending_approvals(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM pending_approvals
                WHERE status = 'PENDING'
                ORDER BY id ASC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def get_approval_request(self, approval_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM pending_approvals WHERE id = ?",
                (approval_id,),
            ).fetchone()
            return dict(row) if row else None

    def resolve_approval_request(self, approval_id: int, status: str, note: str = "") -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE pending_approvals
                SET status = ?, resolved_at = ?, resolved_note = ?
                WHERE id = ?
                """,
                (status.upper(), now, note, approval_id),
            )

    def is_trading_halted(self) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM system_state WHERE key = 'trading_halted'"
            ).fetchone()
            return bool(row and row["value"] == "1")

    def set_trading_halted(self, halted: bool) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO system_state (key, value, updated_at)
                VALUES ('trading_halted', ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                ("1" if halted else "0", now),
            )

    def save_macro_indicator(self, ind: MacroIndicator) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO macro_snapshots
                (series_id, name_ko, category, value, prev_value, estimate, unit, observation_date, source, collected_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(series_id) DO UPDATE SET
                    name_ko = excluded.name_ko,
                    category = excluded.category,
                    value = excluded.value,
                    prev_value = excluded.prev_value,
                    estimate = excluded.estimate,
                    unit = excluded.unit,
                    observation_date = excluded.observation_date,
                    source = excluded.source,
                    collected_at = excluded.collected_at
                """,
                (
                    ind.series_id,
                    ind.name_ko,
                    ind.category,
                    ind.value,
                    ind.prev_value,
                    ind.estimate,
                    ind.unit,
                    ind.observation_date,
                    ind.source,
                    ind.collected_at,
                ),
            )

    def get_latest_macro_indicators(self) -> list[MacroIndicator]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM macro_snapshots ORDER BY category ASC, series_id ASC"
            ).fetchall()
            return [
                MacroIndicator(
                    series_id=r["series_id"],
                    name_ko=r["name_ko"],
                    category=r["category"],
                    value=float(r["value"]),
                    prev_value=float(r["prev_value"]) if r["prev_value"] is not None else None,
                    estimate=float(r["estimate"]) if r["estimate"] is not None else None,
                    unit=str(r["unit"] or ""),
                    observation_date=str(r["observation_date"]),
                    source=str(r["source"]),
                    collected_at=str(r["collected_at"]),
                )
                for r in rows
            ]

    def set_macro_regime(self, regime: str, note: str = "") -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO system_state (key, value, updated_at)
                VALUES ('macro_regime', ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (regime.upper(), now),
            )
            conn.execute(
                """
                INSERT INTO system_state (key, value, updated_at)
                VALUES ('macro_regime_note', ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (note, now),
            )

    def get_macro_regime(self) -> tuple[str, str]:
        with self._connect() as conn:
            r1 = conn.execute(
                "SELECT value FROM system_state WHERE key = 'macro_regime'"
            ).fetchone()
            r2 = conn.execute(
                "SELECT value FROM system_state WHERE key = 'macro_regime_note'"
            ).fetchone()
            regime = str(r1["value"]) if r1 else "NEUTRAL"
            note = str(r2["value"]) if r2 else "기본 중립 상태"
            return regime, note

    def get_active_exposures(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    ticker,
                    COALESCE(SUM(CASE WHEN side = 'BUY' THEN order_usd ELSE 0 END), 0) -
                    COALESCE(SUM(CASE WHEN side = 'SELL' THEN order_usd ELSE 0 END), 0) AS net_usd
                FROM paper_orders
                WHERE status IN ('SUBMITTED', 'DRY_RUN')
                GROUP BY ticker
                HAVING net_usd > 0
                ORDER BY net_usd DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]
