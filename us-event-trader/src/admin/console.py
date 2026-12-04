"""관리자(나) 통제 콘솔: 현황 조회 · 결재 승인/반려 · 긴급 킬 스위치 ON/OFF."""

import argparse
import sys

from config.settings import Settings
from src.back_office.db import EventStore
from src.front_office.kis_paper import KISPaperBroker


def approve_request(
    approval_id: int,
    settings: Settings,
    store: EventStore,
    broker: KISPaperBroker,
) -> bool:
    item = store.get_approval_request(approval_id)
    if not item:
        print(f"[관리자] 결재 번호 #{approval_id}를 찾을 수 없습니다.")
        return False
    if item["status"] != "PENDING":
        print(f"[관리자] 결재 번호 #{approval_id}는 이미 처리되었습니다 (상태: {item['status']}).")
        return False

    order = broker.place_us_order(
        ticker=item["ticker"],
        side=item["action"],
        order_usd=float(item["order_usd"]),
    )
    store.save_order(
        event_dedup_key=item["event_dedup_key"],
        order=order,
        order_usd=float(item["order_usd"]),
        event_type=item["event_type"],
    )
    store.resolve_approval_request(
        approval_id,
        status="APPROVED",
        note=f"{order.status} / {order.order_no}",
    )
    print(
        f"[관리자 승인 완료 #{approval_id}] 프론트오피스 주문 전달 -> "
        f"{order.side} {order.ticker} {order.quantity}주 @ ${order.price_usd:.2f} "
        f"[{order.status}] ({order.message})"
    )
    return True


def reject_request(approval_id: int, store: EventStore, note: str = "") -> bool:
    item = store.get_approval_request(approval_id)
    if not item:
        print(f"[관리자] 결재 번호 #{approval_id}를 찾을 수 없습니다.")
        return False
    if item["status"] != "PENDING":
        print(f"[관리자] 결재 번호 #{approval_id}는 이미 처리되었습니다 (상태: {item['status']}).")
        return False

    store.resolve_approval_request(approval_id, status="REJECTED", note=note or "관리자 반려")
    print(f"[관리자 반려 완료 #{approval_id}] {item['action']} {item['ticker']} (${item['order_usd']:.0f})")
    return True


def print_status(settings: Settings, store: EventStore) -> None:
    halted = store.is_trading_halted()
    pending = store.list_pending_approvals()
    exposures = store.get_active_exposures()
    today_orders = store.count_today_orders()
    today_pnl = store.get_today_realized_pnl()
    macro_regime, macro_note = store.get_macro_regime()
    macro_inds = store.get_latest_macro_indicators()

    print("=== [관리자 데스크 현황] ===")
    print(f"- 실행 모드     : APPROVAL={settings.approval_mode} | DRY_RUN={settings.dry_run} | KIS={settings.kis_mode}")
    print(f"- AI 두뇌       : {settings.ai_backend} ({settings.ollama_model})")
    print(f"- 미국 매크로   : {macro_regime} ({macro_note})")
    print(f"- 긴급정지(HALT): {'ON (매수 중단됨)' if halted else 'OFF (정상 운영)'}")
    print(f"- 오늘 주문 수  : {today_orders} / {settings.max_daily_orders}")
    print(f"- 오늘 실현손익 : ${today_pnl:+.2f} (킬 스위치 한도: -${settings.daily_loss_limit_usd:.0f})")
    print(f"- 승인 대기 건수: {len(pending)}건")
    if macro_inds:
        print("- 최신 미국 거시지표:")
        for ind in macro_inds[:6]:
            print(f"    * {ind.name_ko}: {ind.value}{ind.unit} (기준일 {ind.observation_date})")
    if exposures:
        print("- 종목별 모의 보유 노출:")
        for row in exposures:
            print(
                f"    * {row['ticker']}: ${row['net_usd']:.0f} "
                f"(상한 ${settings.max_ticker_exposure_usd:.0f})"
            )
    else:
        print("- 종목별 모의 보유 노출: 없음")


def print_pending(store: EventStore) -> None:
    items = store.list_pending_approvals()
    if not items:
        print("[관리자] 현재 승인 대기 중인 주문 제안이 없습니다.")
        return

    print(f"=== [승인 대기 결재함: {len(items)}건] ===")
    for it in items:
        print(
            f"#{it['id']} | {it['action']} {it['ticker']} ${it['order_usd']:.0f} "
            f"| 유형={it['event_type']} | 생성={it['created_at']}"
        )
        print(f"    사유: {it['reason']}")
        print(f"    요약: {it['summary_ko']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="US Event-Driven Admin Control Console")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="현재 시스템·포지션·결재함 상태 확인")
    sub.add_parser("pending", help="관리자 승인 대기 중인 제안 목록 조회")

    p_app = sub.add_parser("approve", help="특정 번호의 주문 제안을 승인해 모의주문 실행")
    p_app.add_argument("id", type=int, help="결재 번호")

    p_rej = sub.add_parser("reject", help="특정 번호의 주문 제안을 반려")
    p_rej.add_argument("id", type=int, help="결재 번호")
    p_rej.add_argument("note", nargs="*", help="반려 사유 (선택)")

    sub.add_parser("halt", help="긴급 킬 스위치 ON (모든 신규 매수 즉시 중단)")
    sub.add_parser("resume", help="긴급 킬 스위치 OFF (신규 매수 재개)")

    args = parser.parse_args()
    settings = Settings.load()
    store = EventStore(settings.db_path)

    if args.command == "status":
        print_status(settings, store)
    elif args.command == "pending":
        print_pending(store)
    elif args.command == "approve":
        broker = KISPaperBroker(settings)
        ok = approve_request(args.id, settings, store, broker)
        if not ok:
            sys.exit(1)
    elif args.command == "reject":
        ok = reject_request(args.id, store, " ".join(args.note))
        if not ok:
            sys.exit(1)
    elif args.command == "halt":
        store.set_trading_halted(True)
        print("[관리자] 긴급 정지(HALT) 활성화 완료: 모든 신규 매수가 차단됩니다. (보유 종목 악재 청산은 유지)")
    elif args.command == "resume":
        store.set_trading_halted(False)
        print("[관리자] 긴급 정지(HALT) 해제 완료: 정상 모니터링·심사 모드로 복귀합니다.")


if __name__ == "__main__":
    main()
