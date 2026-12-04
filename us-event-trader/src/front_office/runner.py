"""프론트오피스 실행 봇: 공식 뉴스·공시 수집 -> 백오피스 심사 요청 -> 관리자 승인/모의주문 체결."""

import argparse
from datetime import datetime, timezone
import time

from config.settings import Settings
from src.back_office.analyzer.router import run_analysis
from src.back_office.db import EventStore
from src.back_office.risk_manager import evaluate_trade_decision
from src.front_office.collectors.finnhub_news import fetch_finnhub_news
from src.front_office.collectors.sec_edgar import fetch_recent_8k_filings
from src.front_office.kis_paper import KISPaperBroker
from src.front_office.telegram_bot import send_telegram_message
from src.models import EventItem


def _build_demo_events() -> list[EventItem]:
    now = datetime.now(timezone.utc).isoformat()
    return [
        EventItem(
            source="demo",
            external_id="demo-001",
            ticker="NVDA",
            headline="NVIDIA beats estimates and raises guidance on strong AI data center demand",
            summary="Quarterly revenue beat consensus by 12% and full-year guidance was raised.",
            url="https://example.com/nvda-earnings",
            published_at=now,
        ),
        EventItem(
            source="demo",
            external_id="demo-002",
            ticker="NVDA",
            headline="NVIDIA signs multi-billion contract for sovereign AI supercomputers",
            summary="New $5 billion contract announced separately from quarterly earnings.",
            url="https://example.com/nvda-contract",
            published_at=now,
        ),
        EventItem(
            source="demo",
            external_id="demo-003",
            ticker="XYZ",
            headline="XYZ Corp announces secondary public offering of common stock",
            summary="Company files Form 8-K for dilutive public offering.",
            url="https://example.com/xyz-offering",
            published_at=now,
        ),
    ]


def collect_events(settings: Settings, demo: bool = False) -> list[EventItem]:
    if demo:
        return _build_demo_events()

    events: list[EventItem] = []
    try:
        events.extend(fetch_recent_8k_filings(settings.sec_user_agent))
    except Exception as exc:
        print(f"[프론트오피스 경고] SEC EDGAR 수집 실패: {exc}")

    if settings.finnhub_api_key:
        try:
            events.extend(
                fetch_finnhub_news(
                    api_key=settings.finnhub_api_key,
                    watchlist=settings.watchlist_tickers,
                )
            )
        except Exception as exc:
            print(f"[프론트오피스 경고] Finnhub 수집 실패: {exc}")
    else:
        print("[프론트오피스 안내] FINNHUB_API_KEY가 비어 있어 Finnhub 뉴스 수집은 건너뜁니다.")

    return events


def run_cycle(
    settings: Settings,
    store: EventStore,
    broker: KISPaperBroker,
    demo: bool = False,
) -> int:
    events = collect_events(settings, demo=demo)
    processed = 0

    for event in events:
        if store.exists_event(event.dedup_key):
            continue

        store.save_event(event)
        analysis = run_analysis(event, settings, force_rule=demo)
        store.save_analysis(analysis)
        decision = evaluate_trade_decision(analysis, settings, store)

        execution_line = f"백오피스 심사: {decision.action} ({decision.reason})"

        if decision.should_trade:
            if settings.approval_mode == "manual":
                approval_id = store.create_approval_request(
                    event_dedup_key=event.dedup_key,
                    decision=decision,
                    summary_ko=analysis.summary_ko,
                )
                execution_line = (
                    f"[관리자 결재 대기 #{approval_id}] {decision.action} {decision.ticker} "
                    f"${decision.order_usd:.0f} | 승인 명령: python -m src.admin.console approve {approval_id}"
                )
            else:
                order = broker.place_us_order(
                    ticker=decision.ticker,
                    side=decision.action,
                    order_usd=decision.order_usd,
                )
                store.save_order(
                    event.dedup_key,
                    order,
                    decision.order_usd,
                    event_type=decision.event_type,
                )
                execution_line = (
                    f"[프론트오피스 체결:{order.status}] {order.side} {order.ticker} "
                    f"{order.quantity}주 @ ${order.price_usd:.2f} ({order.message})"
                )

        if analysis.impact_score >= 7 or decision.should_trade:
            msg = (
                f"[{event.source.upper()}] {analysis.ticker or '미상'} | "
                f"유형: {analysis.event_type} | 파급력: {analysis.impact_score}/10 | "
                f"감성: {analysis.sentiment:+.2f}\n"
                f"요약: {analysis.summary_ko}\n"
                f"{execution_line}\n"
                f"원문: {event.url}"
            )
            send_telegram_message(settings.telegram_bot_token, settings.telegram_chat_id, msg)

        processed += 1

    print(
        f"[프론트오피스 사이클 완료] 신규 {processed}건 "
        f"(AI={settings.ai_backend}, APPROVAL={settings.approval_mode}, "
        f"DRY_RUN={settings.dry_run}, KIS={settings.kis_mode})"
    )
    return processed


def main() -> None:
    parser = argparse.ArgumentParser(description="US Event-Driven Front Office Bot")
    parser.add_argument("--demo", action="store_true", help="샘플 이벤트로 1회 오프라인 테스트")
    parser.add_argument("--once", action="store_true", help="실제 공식 API로 1회만 수집·심사 실행")
    args = parser.parse_args()

    settings = Settings.load()
    store = EventStore(settings.db_path)
    broker = KISPaperBroker(settings)

    if args.demo:
        run_cycle(settings, store, broker, demo=True)
        return

    if args.once:
        run_cycle(settings, store, broker, demo=False)
        return

    print(
        f"프론트오피스 실시간 모니터링 시작 (주기: {settings.poll_interval_seconds}초, "
        f"AI={settings.ai_backend}, APPROVAL={settings.approval_mode}, DRY_RUN={settings.dry_run})"
    )
    while True:
        run_cycle(settings, store, broker, demo=False)
        time.sleep(settings.poll_interval_seconds)


if __name__ == "__main__":
    main()
