"""백오피스 리스크 심사팀: 이벤트 유형별 쿨다운 · 종목 최대 한도 · 악재 즉시 청산 · 킬 스위치."""

from config.settings import Settings
from src.back_office.db import EventStore
from src.models import AnalysisResult, TradeDecision


def evaluate_trade_decision(
    analysis: AnalysisResult,
    settings: Settings,
    store: EventStore,
) -> TradeDecision:
    ticker = analysis.ticker.strip().upper()
    ev_type = analysis.event_type.strip().lower() or "other"

    if not ticker:
        return TradeDecision(False, "SKIP", "", 0.0, "종목 티커 미식별", ev_type)

    if settings.watchlist_tickers and ticker not in settings.watchlist_tickers:
        return TradeDecision(False, "SKIP", ticker, 0.0, "관심 종목(WATCHLIST) 외 종목", ev_type)

    current_exposure = store.get_ticker_net_exposure_usd(ticker)

    # 1. [예외 규칙] 보유 중인 종목에 대형 악재가 발생하면 쿨다운·매수정지 무시하고 즉시 청산(SELL) 권고
    if (
        current_exposure > 0
        and analysis.impact_score >= settings.sell_bad_news_impact
        and analysis.sentiment <= settings.sell_bad_news_sentiment
    ):
        return TradeDecision(
            should_trade=True,
            action="SELL",
            ticker=ticker,
            order_usd=current_exposure,
            reason=(
                f"[악재 반전 즉시 청산] 보유 노출(${current_exposure:.0f}) 청산 권고 "
                f"(유형={ev_type}, 파급력={analysis.impact_score}/10, 감성={analysis.sentiment:+.2f})"
            ),
            event_type=ev_type,
        )

    # 2. 관리자 긴급 정지(HALT) 체크
    if store.is_trading_halted():
        return TradeDecision(
            False, "HOLD", ticker, 0.0, "관리자 긴급 정지(HALT) 상태: 신규 매수 중단", ev_type
        )

    # 3. 일일 손실 한도 킬 스위치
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

    # 4. 일일 최대 주문 횟수 제한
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

    # 5. AI 파급력·호재 기준 확인
    if analysis.impact_score < settings.min_impact_score:
        return TradeDecision(
            False,
            "SKIP",
            ticker,
            0.0,
            f"파급력 점수 미달 ({analysis.impact_score} < {settings.min_impact_score})",
            ev_type,
        )

    if analysis.sentiment < settings.min_sentiment_score:
        return TradeDecision(
            False,
            "SKIP",
            ticker,
            0.0,
            f"호재 점수 미달 ({analysis.sentiment:.2f} < {settings.min_sentiment_score:.2f})",
            ev_type,
        )

    # 6. 같은 종목 + 같은 이벤트 유형만 3시간 쿨다운 (다른 유형의 새 호재는 통과!)
    if store.is_event_type_in_cooldown(ticker, ev_type, settings.ticker_cooldown_minutes):
        return TradeDecision(
            False,
            "SKIP",
            ticker,
            0.0,
            f"동일 사건 유형({ev_type}) 쿨다운 중 ({settings.ticker_cooldown_minutes}분)",
            ev_type,
        )

    # 7. 동일 종목 최대 누적 한도(Position Cap) 확인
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

    order_usd = min(settings.max_order_usd, remaining_cap)
    pyramid_tag = " [별개 새 호재 추가 진입]" if current_exposure > 0 else ""

    return TradeDecision(
        should_trade=True,
        action="BUY",
        ticker=ticker,
        order_usd=order_usd,
        reason=(
            f"강한 호재 이벤트 통과{pyramid_tag} "
            f"(유형={ev_type}, 파급력={analysis.impact_score}/10, 감성={analysis.sentiment:+.2f}, "
            f"종목누적 ${current_exposure:.0f}->${current_exposure + order_usd:.0f})"
        ),
        event_type=ev_type,
    )
