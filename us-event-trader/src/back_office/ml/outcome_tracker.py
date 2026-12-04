"""백오피스 데이터·학습팀: 이벤트 발생 이후 실제 주가 수익률(+5분/+1시간/+1일) 자동 기록기."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

from config.settings import Settings

TARGET_UP_THRESHOLD = 0.01  # +1.0% 이상 상승 시 label_up = 1


def _fetch_price_after(ticker: str, event_dt: datetime) -> tuple[float | None, float | None, float | None, float | None]:
    try:
        import yfinance as yf
    except ImportError as exc:
        raise RuntimeError(
            "주가 반응 추적을 위해 'pip install yfinance' 설치가 필요합니다."
        ) from exc

    start = (event_dt - timedelta(days=1)).strftime("%Y-%m-%d")
    end = (event_dt + timedelta(days=3)).strftime("%Y-%m-%d")

    hist_5m = yf.Ticker(ticker).history(start=start, end=end, interval="5m")
    if hist_5m.empty:
        return None, None, None, None

    if hist_5m.index.tz is None:
        hist_5m.index = hist_5m.index.tz_localize("UTC")
    else:
        hist_5m.index = hist_5m.index.tz_convert("UTC")

    after_event = hist_5m[hist_5m.index >= event_dt]
    if after_event.empty:
        return None, None, None, None

    entry_price = float(after_event.iloc[0]["Open"])
    if entry_price <= 0:
        return None, None, None, None

    def _ret_at(delta: timedelta) -> float | None:
        target_ts = event_dt + delta
        sliced = hist_5m[hist_5m.index >= target_ts]
        if sliced.empty:
            return None
        px = float(sliced.iloc[0]["Close"])
        return round((px - entry_price) / entry_price, 6)

    ret_5m = _ret_at(timedelta(minutes=5))
    ret_1h = _ret_at(timedelta(hours=1))
    ret_1d = _ret_at(timedelta(days=1))
    return entry_price, ret_5m, ret_1h, ret_1d


def update_outcomes(db_path: Path, limit: int = 30) -> int:
    if not db_path.exists():
        print(f"[안내] DB 파일이 아직 없습니다: {db_path}")
        return 0

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    updated = 0
    try:
        rows = conn.execute(
            """
            SELECT a.event_dedup_key, a.ticker, e.published_at
            FROM analyses a
            JOIN events e ON e.dedup_key = a.event_dedup_key
            LEFT JOIN event_outcomes o ON o.event_dedup_key = a.event_dedup_key
            WHERE a.ticker IS NOT NULL AND a.ticker != ''
              AND (o.event_dedup_key IS NULL OR o.ret_1d IS NULL)
            ORDER BY e.published_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        now_iso = datetime.now(timezone.utc).isoformat()
        for row in rows:
            ticker = str(row["ticker"]).strip().upper()
            try:
                ev_dt = datetime.fromisoformat(str(row["published_at"]).replace("Z", "+00:00"))
                if ev_dt.tzinfo is None:
                    ev_dt = ev_dt.replace(tzinfo=timezone.utc)
            except ValueError:
                continue

            entry_px, r5m, r1h, r1d = _fetch_price_after(ticker, ev_dt)
            if entry_px is None:
                continue

            ref_ret = r1h if r1h is not None else r1d
            label_up = None if ref_ret is None else (1 if ref_ret >= TARGET_UP_THRESHOLD else 0)

            with conn:
                conn.execute(
                    """
                    INSERT INTO event_outcomes
                    (event_dedup_key, ticker, entry_price_usd, ret_5m, ret_1h, ret_1d, label_up, recorded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(event_dedup_key) DO UPDATE SET
                        ret_5m = COALESCE(excluded.ret_5m, event_outcomes.ret_5m),
                        ret_1h = COALESCE(excluded.ret_1h, event_outcomes.ret_1h),
                        ret_1d = COALESCE(excluded.ret_1d, event_outcomes.ret_1d),
                        label_up = COALESCE(excluded.label_up, event_outcomes.label_up),
                        recorded_at = excluded.recorded_at
                    """,
                    (row["event_dedup_key"], ticker, entry_px, r5m, r1h, r1d, label_up, now_iso),
                )
            updated += 1
            print(f"[수익률 기록] {ticker} 기준=${entry_px:.2f} | +5m={r5m} | +1h={r1h} | +1d={r1d} | label={label_up}")
    finally:
        conn.close()

    print(f"[백오피스 수익률 추적 완료] 총 {updated}건 갱신")
    return updated


def main() -> None:
    settings = Settings.load()
    update_outcomes(settings.db_path)


if __name__ == "__main__":
    main()
