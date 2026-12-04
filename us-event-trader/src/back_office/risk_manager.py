"""백오피스 리스크 심사팀: 비상장 필터링 · 미국 매크로 레짐 방어 · 이벤트별 쿨다운 · 종목 상한 · 악재 즉시 청산."""

from config.settings import Settings
from src.back_office.db import EventStore
from src.models import AnalysisResult, TickerImpact, TradeDecision


def evaluate_impact_decision(
    impact: TickerImpact,
    settings: Settings,
    store: EventStore,
) -> TradeDecision:
    ticker = impact.ticker.strip().upper()
    ev_type = impact.event_type.strip().lower() or "other"

    if not ticker:
        return TradeDecision(False, "SKIP", "", 0.0, "종목 티커 미식별", ev_type)

    if not impact.is_listed:
        return TradeDecision(
            False,
            "SKIP",
            ticker,
            0.0,
            f"비상장 기업 필터링({impact.company_name}): 미국 증시 직접 주문 불가",
            ev_type,
        )

    if settings.watchlist_tickers and ticker not in settings.watchlist_tickers:
        return TradeDecision(False, "SKIP", ticker, 0.0, "관심 종목(WATCHLIST) 외 종목", ev_type)

    current_exposure = store.get_ticker_net_exposure_usd(ticker)

    if (
        current_exposure > 0
        and impact.impact_score >= settings.sell_bad_news_impact
        and impact.sentiment <= settings.sell_bad_news_sentiment
    ):
        return TradeDecision(
            should_trade=True,
            action="SELL",
            ticker=ticker,
            order_usd=current_exposure,
            reason=(
                f"[악재 반전 즉시 청산] 보유 노출(${current_exposure:.0f}) 전량 청산 권고 "
                f"(유형={ev_type}, 파급력={impact.impact_score}/10, 감성={impact.sentiment:+.2f})"
            ),
            event_type=ev_type,
        )

    if store.is_trading_halted():
        return TradeDecision(
            False, "HOLD", ticker, 0.0, "관리자 긴급 정지(HALT) 상태: 신규 매수 중단", ev_type
        )

    today_pnl = store.get_today_realized_pnl()
    if today_pnl <= -abs(settings.daily_loss_limit_usd):
        return TradeDecision(
            False,
            "HOLD",
            ticker,
            0.0,
            f"킬 스위치 발동: 일일 손실({today_pnl:.2f} USD)이 한도 초과",
            ev_type,
        )

    today_orders = store.count_today_orders()
    if today_orders >= settings.max_daily_orders:
        return TradeDecision(
            False,
            "HOLD",
            ticker,
            0.0,
            f"일일 최대 진입 횟수 도달 ({today_orders}/{settings.max_daily_orders})",
            ev_type,
        )

    macro_regime, _ = store.get_macro_regime()
    effective_min_impact = settings.min_impact_score
    size_multiplier = 1.0
    macro_note = ""

    if macro_regime == "RISK_OFF":
        effective_min_impact = min(10, settings.min_impact_score + settings.risk_off_extra_impact)
        size_multiplier = settings.risk_off_size_multiplier
        macro_note = f" [매크로 RISK_OFF 방어: 기준 {effective_min_impact}점↑, 금액 {int(size_multiplier*100)}%]"

    if impact.impact_score < effective_min_impact:
        return TradeDecision(
            False,
            "SKIP",
            ticker,
            0.0,
            f"파급력 점수 미달 ({impact.impact_score} < {effective_min_impact}){macro_note}",
            ev_type,
        )

    if impact.sentiment < settings.min_sentiment_score:
        return TradeDecision(
            False,
            "SKIP",
            ticker,
            0.0,
            f"호재 점수 미달 ({impact.sentiment:.2f} < {settings.min_sentiment_score:.2f})",
            ev_type,
        )

    if store.is_event_type_in_cooldown(ticker, ev_type, settings.ticker_cooldown_minutes):
        return TradeDecision(
            False,
            "SKIP",
            ticker,
            0.0,
            f"동일 사건 유형({ev_type}) 쿨다운 중 ({settings.ticker_cooldown_minutes}분)",
            ev_type,
        )

    remaining_cap = settings.max_ticker_exposure_usd - current_exposure
    if remaining_cap <= 0:
        return TradeDecision(
            False,
            "HOLD",
            ticker,
            0.0,
            f"종목 최대 누적 한도 도달 (${current_exposure:.0f}/${settings.max_ticker_exposure_usd:.0f})",
            ev_type,
        )

    target_usd = round(settings.max_order_usd * size_multiplier, 2)
    order_usd = min(target_usd, remaining_cap)
    pyramid_tag = " [별개 새 호재 추가 진입]" if current_exposure > 0 else ""

    return TradeDecision(
        should_trade=True,
        action="BUY",
        ticker=ticker,
        order_usd=order_usd,
        reason=(
            f"강한 호재 이벤트 통과{pyramid_tag}{macro_note} "
            f"(유형={ev_type}, 파급력={impact.impact_score}/10, 감성={impact.sentiment:+.2f}, "
            f"종목누적 ${current_exposure:.0f}->${current_exposure + order_usd:.0f})"
        ),
        event_type=ev_type,
    )


def evaluate_trade_decision(
    analysis: AnalysisResult,
    settings: Settings,
    store: EventStore,
) -> TradeDecision:
    if analysis.impacts:
        return evaluate_impact_decision(analysis.impacts[0], settings, store)

    single = TickerImpact(
        ticker=analysis.ticker,
        company_name=analysis.ticker,
        is_listed=True,
        event_type=analysis.event_type,
        sentiment=analysis.sentiment,
        impact_score=analysis.impact_score,
        direction="BUY" if analysis.sentiment >= 0.6 else ("SELL" if analysis.sentiment <= -0.6 else "WATCH"),
        reason_ko=analysis.summary_ko,
    )
    return evaluate_impact_decision(single, settings, store)
