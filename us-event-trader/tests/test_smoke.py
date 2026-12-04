from pathlib import Path
import tempfile
import unittest

from config.settings import Settings
from src.admin.console import approve_request
from src.back_office.analyzer.gemini_scorer import _heuristic_fallback
from src.back_office.db import EventStore
from src.back_office.macro_regime import evaluate_macro_regime
from src.back_office.risk_manager import evaluate_impact_decision, evaluate_trade_decision
from src.front_office.kis_paper import KISPaperBroker
from src.front_office.runner import run_cycle
from src.models import AnalysisResult, EventItem, MacroIndicator, TickerImpact


class ThreeDepartmentPipelineTest(unittest.TestCase):
    def test_multi_ticker_unlisted_filter_and_pyramid(self) -> None:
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
            self.assertEqual(len(pending), 3)
            self.assertEqual((pending[0]["ticker"], pending[0]["action"]), ("NVDA", "BUY"))
            self.assertEqual((pending[1]["ticker"], pending[1]["action"]), ("NVDA", "BUY"))
            self.assertEqual((pending[2]["ticker"], pending[2]["action"]), ("NVDA", "SELL"))
            self.assertNotIn("SPACEX", [p["ticker"] for p in pending])

            self.assertTrue(approve_request(pending[0]["id"], settings, store, broker))
            self.assertTrue(approve_request(pending[1]["id"], settings, store, broker))
            self.assertEqual(store.get_ticker_net_exposure_usd("NVDA"), 1000.0)

            self.assertTrue(approve_request(pending[2]["id"], settings, store, broker))
            self.assertEqual(store.get_ticker_net_exposure_usd("NVDA"), 0.0)

    def test_unlisted_company_always_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "unlisted.db"
            settings = Settings(dry_run=True, kis_mode="paper", db_path=db_path)
            store = EventStore(db_path)

            spacex = TickerImpact(
                ticker="SPACEX",
                company_name="SpaceX",
                is_listed=False,
                event_type="executive",
                sentiment=0.95,
                impact_score=10,
                direction="WATCH",
                reason_ko="비상장 호재",
            )
            decision = evaluate_impact_decision(spacex, settings, store)
            self.assertFalse(decision.should_trade)
            self.assertIn("비상장", decision.reason)

    def test_macro_risk_off_tightens_rules_and_cuts_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "macro.db"
            settings = Settings(
                dry_run=True,
                kis_mode="paper",
                min_impact_score=8,
                risk_off_extra_impact=1,
                risk_off_size_multiplier=0.5,
                max_order_usd=500.0,
                db_path=db_path,
            )
            store = EventStore(db_path)

            bad_macro = [
                MacroIndicator("CPIAUCSL", "미국 CPI 물가", "inflation", 3.6, 3.2, 3.3, "%", "2026-12-04", "test"),
                MacroIndicator("ICSA", "신규 실업급여 청구건수", "labor", 265000, 220000, 225000, "건", "2026-12-04", "test"),
                MacroIndicator("SP_GLOBAL_PMI", "S&P Global 제조업 PMI", "pmi", 47.2, 49.5, 49.8, "pt", "2026-12-04", "test"),
            ]
            regime, note = evaluate_macro_regime(bad_macro)
            self.assertEqual(regime, "RISK_OFF")
            store.set_macro_regime(regime, note)

            score8 = TickerImpact("MSFT", "Microsoft", True, "contract", 0.85, 8, "BUY", "호재")
            d8 = evaluate_impact_decision(score8, settings, store)
            self.assertFalse(d8.should_trade)
            self.assertIn("RISK_OFF", d8.reason)

            score9 = TickerImpact("MSFT", "Microsoft", True, "contract", 0.90, 9, "BUY", "초대형 계약")
            d9 = evaluate_impact_decision(score9, settings, store)
            self.assertTrue(d9.should_trade)
            self.assertEqual(d9.order_usd, 250.0)

    def test_admin_halt_and_live_mode_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "halt.db"
            settings = Settings(dry_run=True, kis_mode="paper", db_path=db_path)
            store = EventStore(db_path)
            store.set_trading_halted(True)

            good = AnalysisResult("k1", "AAPL", "contract", 0.9, 9, 0.9, "호재", "test")
            d = evaluate_trade_decision(good, settings, store)
            self.assertFalse(d.should_trade)
            self.assertIn("긴급 정지", d.reason)

        with self.assertRaises(ValueError):
            KISPaperBroker(Settings(dry_run=True, kis_mode="live"))

        ev = EventItem("demo", "jh-1", "", "엔비디아 젠슨황 퇴임 후 스페이스X 공동CEO 이직", "", "", "2026-12-04T00:00:00Z")
        res = _heuristic_fallback(ev)
        tickers = {imp.ticker: imp.is_listed for imp in res.impacts}
        self.assertEqual(tickers.get("NVDA"), True)
        self.assertEqual(tickers.get("SPACEX"), False)


if __name__ == "__main__":
    unittest.main()
