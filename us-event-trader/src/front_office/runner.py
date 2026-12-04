"""프론트오피스 실행 봇: 기업 공시·뉴스 + 미국 거시경제 지표 수집 -> 백오피스 다중종목·레짐 심사 -> 결재/체결."""

import argparse
from datetime import datetime, timezone
import time

from config.settings import Settings
from src.back_office.analyzer.router import run_analysis
from src.back_office.db import EventStore
from src.back_office.macro_regime import evaluate_macro_regime
from src.back_office.risk_manager import evaluate_impact_decision
from src.front_office.collectors.finnhub_news import fetch_finnhub_news
from src.front_office.collectors.macro_indicators import (
    fetch_fred_indicators,
    fetch_us_economic_calendar,
    indicators_to_events,
)
from src.front_office.collectors.sec_edgar import fetch_recent_8k_filings
from src.front_office.kis_paper import KISPaperBroker
from src.front_office.telegram_bot import send_telegram_message
from src.models import EventItem, MacroIndicator, TickerImpact


def _build_demo_macro() -> list[MacroIndicator]:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return [
        MacroIndicator(
            series_id="ICSA",
            name_ko="미국 주간 신규 실업급여 청구건수",
            category="labor",
            value=215000.0,
            prev_value=218000.0,
            estimate=220000.0,
            unit="건",
            observation_date=today,
            source="demo",
        ),
        MacroIndicator(
            series_id="SP_GLOBAL_PMI",
            name_ko="S&P Global 미국 제조업 PMI",
            category="pmi",
            value=52.4,
            prev_value=51.8,
            estimate=51.9,
            unit="pt",
            observation_date=today,
            source="demo",
        ),
    ]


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
            ticker="NVDA",
            headline="Jensen Huang steps down as NVIDIA CEO to join SpaceX as co-CEO",
            summary="Hypothetical executive departure impacting NVDA negatively and SpaceX (unlisted).",
            url="https://example.com/nvda-spacex",
            published_at=now,
        ),
    ]


def refresh_macro_context(
    settings: Settings,
    store: EventStore,
    demo: bool = False,
) -> tuple[str, str, list[EventItem]]:
    indicators: list[MacroIndicator] = []
    macro_events: list[EventItem] = []

    if demo:
        indicators = _build_demo_macro()
    else:
        if settings.fred_api_key:
            fred_inds = fetch_fred_indicators(settings.fred_api_key)
            indicators.extend(fred_inds)
            macro_events.extend(indicators_to_events(fred_inds))
        if settings.finnhub_api_key:
            try:
                cal_inds, cal_events = fetch_us_economic_calendar(settings.finnhub_api_key)
                indicators.extend(cal_inds)
                macro_events.extend(cal_events)
            except Exception as exc:
                print(f"[프론트오피스 경고] 경제 캘린더 수집 실패: {exc}")

    for ind in indicators:
        store.save_macro_indicator(ind)

    latest = store.get_latest_macro_indicators()
    regime, note = evaluate_macro_regime(latest)
    store.set_macro_regime(regime, note)
    return regime, note, macro_events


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
    regime, regime_note, macro_events = refresh_macro_context(settings, store, demo=demo)
    events = macro_events + collect_events(settings, demo=demo)
    processed = 0

    for event in events:
        if store.exists_event(event.dedup_key):
            continue

        store.save_event(event)
        analysis = run_analysis(event, settings, force_rule=demo)
        store.save_analysis(analysis)

        if analysis.macro_regime_signal in {"RISK_OFF", "RISK_ON"} and analysis.impact_score >= 8:
            store.set_macro_regime(
                analysis.macro_regime_signal,
                f"속보 반영: {analysis.summary_ko[:80]}",
            )
            regime = analysis.macro_regime_signal

        impacts = analysis.impacts
        if not impacts and analysis.ticker:
            impacts = (
                TickerImpact(
                    ticker=analysis.ticker,
                    company_name=analysis.ticker,
                    is_listed=True,
                    event_type=analysis.event_type,
                    sentiment=analysis.sentiment,
                    impact_score=analysis.impact_score,
                    direction="BUY" if analysis.sentiment >= 0.6 else ("SELL" if analysis.sentiment <= -0.6 else "WATCH"),
                    reason_ko=analysis.summary_ko,
                ),
            )

        decision_lines: list[str] = []
        any_trade = False

        for imp in impacts:
            decision = evaluate_impact_decision(imp, settings, store)
            if decision.should_trade:
                any_trade = True
                if settings.approval_mode == "manual":
                    approval_id = store.create_approval_request(
                        event_dedup_key=event.dedup_key,
                        decision=decision,
                        summary_ko=f"{imp.reason_ko or analysis.summary_ko}",
                    )
                    decision_lines.append(
                        f"  • [{decision.ticker}] 결재 대기 #{approval_id}: {decision.action} ${decision.order_usd:.0f} "
                        f"(승인: python -m src.admin.console approve {approval_id})"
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
                    decision_lines.append(
                        f"  • [{order.ticker}] 체결({order.status}): {order.side} {order.quantity}주 @ ${order.price_usd:.2f}"
                    )
            else:
                listed_tag = "" if imp.is_listed else "[비상장제외] "
                decision_lines.append(
                    f"  • [{imp.ticker or '미상'}] {listed_tag}{decision.action}: {decision.reason}"
                )

        if analysis.impact_score >= 7 or any_trade:
            msg = (
                f"[{event.source.upper()} | 매크로:{regime}] 대표={analysis.ticker or 'MACRO'} | "
                f"유형={analysis.event_type} | 파급력={analysis.impact_score}/10 | 감성={analysis.sentiment:+.2f}\n"
                f"요약: {analysis.summary_ko}\n"
                + ("\n".join(decision_lines) + "\n" if decision_lines else "")
                + f"원문: {event.url}"
            )
            send_telegram_message(settings.telegram_bot_token, settings.telegram_chat_id, msg)

        processed += 1

    print(
        f"[프론트오피스 사이클 완료] 신규 {processed}건 | 매크로={regime} ({regime_note}) "
        f"| AI={settings.ai_backend} | APPROVAL={settings.approval_mode} | DRY_RUN={settings.dry_run}"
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
