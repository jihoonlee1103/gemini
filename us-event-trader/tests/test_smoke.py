from pathlib import Path
import tempfile
import unittest

from config.settings import Settings
from src.admin.console import approve_request
from src.back_office.db import EventStore
from src.back_office.risk_manager import evaluate_trade_decision
from src.front_office.kis_paper import KISPaperBroker
from src.front_office.runner import run_cycle
from src.models import AnalysisResult


class ThreeDepartmentPipelineTest(unittest.TestCase):
    def test_manual_approval_and_event_type_pyramid(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test_events.db"
            settings = Settings(
                dry_run=True,
                approval_mode="manual",
                kis_mode="paper",
                max_order_usd=500.0,
                max_ticker_exposure_usd=1000.0,
                db_path=db_path,
            )
            store = EventStore(db_path)
            broker = KISPaperBroker(settings)

            count = run_cycle(settings, store, broker, demo=True)
            self.assertEqual(count, 3)

            pending = store.list_pending_approvals()
            self.assertEqual(len(pending), 2)
            self.assertEqual(pending[0]["event_type"], "earnings")
            self.assertEqual(pending[1]["event_type"], "contract")

            self.assertEqual(store.count_today_orders(), 0)

            self.assertTrue(approve_request(pending[0]["id"], settings, store, broker))
            self.assertTrue(approve_request(pending[1]["id"], settings, store, broker))
            self.assertEqual(store.count_today_orders(), 2)
            self.assertEqual(store.get_ticker_net_exposure_usd("NVDA"), 1000.0)

            same_type = AnalysisResult(
                event_dedup_key="nvda-earnings-rehash",
                ticker="NVDA",
                event_type="earnings",
                sentiment=0.9,
                impact_score=9,
                confidence=0.9,
                summary_ko="실적 재탕 기사",
                model_name="test",
            )
            d_same = evaluate_trade_decision(same_type, settings, store)
            self.assertFalse(d_same.should_trade)
            self.assertIn("쿨다운", d_same.reason)

            third_catalyst = AnalysisResult(
                event_dedup_key="nvda-third-catalyst",
                ticker="NVDA",
                event_type="mna",
                sentiment=0.9,
                impact_score=9,
                confidence=0.9,
                summary_ko="3번째 새 호재",
                model_name="test",
            )
            d_cap = evaluate_trade_decision(third_catalyst, settings, store)
            self.assertFalse(d_cap.should_trade)
            self.assertIn("최대 누적 한도", d_cap.reason)

            store.set_trading_halted(True)
            bad_news = AnalysisResult(
                event_dedup_key="nvda-bad-news",
                ticker="NVDA",
                event_type="lawsuit",
                sentiment=-0.85,
                impact_score=9,
                confidence=0.9,
                summary_ko="긴급 악재 발생",
                model_name="test",
            )
            d_sell = evaluate_trade_decision(bad_news, settings, store)
            self.assertTrue(d_sell.should_trade)
            self.assertEqual(d_sell.action, "SELL")
            self.assertEqual(d_sell.order_usd, 1000.0)

    def test_admin_halt_blocks_new_buy(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "halt_test.db"
            settings = Settings(dry_run=True, approval_mode="auto", kis_mode="paper", db_path=db_path)
            store = EventStore(db_path)
            store.set_trading_halted(True)

            good_news = AnalysisResult(
                event_dedup_key="msft-good",
                ticker="MSFT",
                event_type="contract",
                sentiment=0.9,
                impact_score=9,
                confidence=0.9,
                summary_ko="대형 계약",
                model_name="test",
            )
            decision = evaluate_trade_decision(good_news, settings, store)
            self.assertFalse(decision.should_trade)
            self.assertIn("긴급 정지", decision.reason)

    def test_live_mode_blocked_by_safety_guard(self) -> None:
        settings = Settings(dry_run=True, kis_mode="live")
        with self.assertRaises(ValueError):
            KISPaperBroker(settings)


if __name__ == "__main__":
    unittest.main()
