"""Offline accounting, causality and spending tests. No API calls or real results."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from trading_lab.agents import LayeredMemory, evidence_reference
from trading_lab.common import config, digest, read, write
from trading_lab.data import cutoff, observation
from trading_lab.llm import OpenRouter
from trading_lab.simulator import execute, metrics, validate_decision


class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.cfg = config()
        self.bar = {"date": "2026-11-17", "open": 100., "close": 110.}

    def decision(self, action, fraction):
        return {"action": action, "target_fraction": fraction,
                "rationale": "Unit test only", "evidence_ids": []}

    def test_round_trip_accounts_for_costs_and_never_borrows(self):
        start = {"cash": 1000., "shares": 0}
        bought, fill = execute(start, self.decision("BUY", 1.), self.bar, self.cfg)
        self.assertEqual(bought["shares"], 9)
        self.assertGreaterEqual(bought["cash"], 0)
        sold, sale = execute(bought, self.decision("SELL", 0.), self.bar, self.cfg)
        self.assertEqual(sold["shares"], 0)
        expected_loss = 9 * 100 * (.0005 + .0005) * 2
        self.assertAlmostEqual(sold["cash"], 1000-expected_loss, places=6)
        self.assertEqual(start, {"cash": 1000., "shares": 0})

    def test_hold_ignores_target_and_selling_cannot_short(self):
        initial = {"cash": 50., "shares": 3}
        held, _ = execute(initial, self.decision("HOLD", 0), self.bar, self.cfg)
        self.assertEqual(held, initial)
        sold, _ = execute(initial, self.decision("SELL", 0), self.bar, self.cfg)
        self.assertEqual(sold["shares"], 0)

    def test_nan_and_invalid_actions_rejected(self):
        for action, fraction in [("BUY", float("nan")), ("BUY", 2), ("SHORT", .5), ("SELL", True)]:
            with self.assertRaises(ValueError):
                validate_decision(self.decision(action, fraction))

    def test_drawdown_includes_initial_equity(self):
        self.assertAlmostEqual(metrics([90, 110, 88], 100)["max_drawdown_pct"], 20)

    def test_dividend_belongs_to_prior_holdings_even_when_sold_at_open(self):
        bar = {**self.bar, "dividends": .98}
        sold, fill = execute({"cash": 0., "shares": 10}, self.decision("SELL", 0.), bar, self.cfg)
        self.assertAlmostEqual(sold["dividend_receivable"], 9.8)
        self.assertAlmostEqual(fill["equity"], sold["cash"] + 9.8)
        bought, fill = execute({"cash": 1000., "shares": 0}, self.decision("BUY", 1.), bar, self.cfg)
        self.assertEqual(fill["dividend_accrual"], 0)

    def test_unpaid_dividends_cannot_fund_buys_and_are_not_accrued_twice(self):
        initial = {"cash": 0., "shares": 10, "dividend_receivable": 1000.}
        after, fill = execute(initial, self.decision("BUY", 1.), self.bar, self.cfg)
        self.assertEqual(after, initial)
        self.assertEqual(fill["filled_quantity"], 0)
        self.assertEqual(fill["dividend_accrual"], 0)


class CausalityTests(unittest.TestCase):
    def test_only_grounded_technical_and_news_aliases_resolve(self):
        obs = {"price_bars": [{"date": "2026-11-17", "volume": 38193100}], "indicators": {"sma5": 354.294000244, "rsi14_ewm": 56.695947}}
        valid = {"abcd"}
        self.assertEqual(evidence_reference("news_id_abcd", obs, valid), "abcd")
        self.assertEqual(evidence_reference("sma5_354.294", obs, valid), "observation.indicators:sma5")
        self.assertEqual(evidence_reference("rsi14_56.696", obs, valid), "observation.indicators:rsi14_ewm")
        self.assertEqual(evidence_reference("price_bars_2026-11-17", obs, valid), "observation.price_bars:2026-11-17")
        self.assertEqual(evidence_reference("observation.price_bars:2026-11-17", obs, valid), "observation.price_bars:2026-11-17")
        self.assertEqual(evidence_reference("observation.indicators:sma5", obs, valid), "observation.indicators:sma5")
        self.assertEqual(evidence_reference("indicators_sma5", obs, valid), "observation.indicators:sma5")
        self.assertEqual(evidence_reference("volume_38193100", obs, valid), "observation.price_bars:2026-11-17:volume")
        self.assertEqual(evidence_reference("observation.price_bars:2026-11-17:volume", obs, valid), "observation.price_bars:2026-11-17:volume")
        with self.assertRaises(ValueError):
            evidence_reference("indicators_fake", obs, valid)
        for invalid in ("sma5_999.000", "price_bars_2026-11-18", "news_id_fake", "volume_999", "observation.price_bars:2026-11-18:volume", None):
            with self.assertRaises(ValueError):
                evidence_reference(invalid, obs, valid)

    def test_observation_excludes_future_prices_and_after_close_news(self):
        bars = [{"date": f"2026-10-{i:02d}", "open": 100+i, "close": 100+i,
                 "high": 101+i, "low": 99+i, "volume": 1000} for i in range(1, 31)]
        bars.append({"date": "2026-11-16", "open": 200, "close": 200,
                     "high": 201, "low": 199, "volume": 1000})
        bars.append({"date": "2026-11-17", "open": 9999, "close": 9999,
                     "high": 10000, "low": 9998, "volume": 1000})
        news = [{"id": "before", "first_seen_utc": "2026-11-16T20:59:00+00:00"},
                {"id": "after", "first_seen_utc": "2026-11-16T21:01:00+00:00"}]
        result = observation({"bars": bars, "news": news}, "2026-11-16", config())
        self.assertEqual(result["price_bars"][-1]["close"], 200)
        self.assertEqual([n["id"] for n in result["news"]], ["before"])
        self.assertEqual(cutoff("2026-11-16").hour, 21)
        self.assertEqual(cutoff("2026-10-16").hour, 20)

    def test_future_memory_never_retrieved(self):
        memory = LayeredMemory()
        memory.add("past", "earnings", "2026-11-15")
        memory.add("future", "earnings", "2026-11-18")
        self.assertEqual([m["id"] for m in memory.retrieve("earnings", "2026-11-16")], ["past"])


class BudgetTests(unittest.TestCase):
    def test_rate_limit_retry_preserves_original_reservation_and_is_bounded(self):
        client = OpenRouter.__new__(OpenRouter)
        original = {"reserved": .03, "http_status": 429, "status": "http_error_reservation_retained", "time": "2026-01-01T00:00:00+00:00"}
        client.ledger = {"entries": {"base": dict(original)}}
        slot, cooldown = client.request_slot("base")
        self.assertNotEqual(slot, "base")
        self.assertEqual(client.ledger["entries"]["base"], original)
        self.assertAlmostEqual(client.committed(), .03)
        client.ledger["entries"][slot] = dict(original)
        next_slot, _ = client.request_slot("base")
        client.ledger["entries"][next_slot] = dict(original)
        with self.assertRaisesRegex(RuntimeError, "retry limit"):
            client.request_slot("base")
        self.assertAlmostEqual(client.committed(), .09)

    def test_unknown_billing_and_other_http_errors_cannot_retry(self):
        client = OpenRouter.__new__(OpenRouter)
        for entry in ({"reserved": .03, "status": "reserved"},
                      {"reserved": .03, "status": "received", "http_status": 200},
                      {"reserved": .03, "status": "http_error_reservation_retained", "http_status": 403}):
            client.ledger = {"entries": {"base": entry}}
            with self.assertRaisesRegex(RuntimeError, "unresolved billing"):
                client.request_slot("base")

    def test_checkpoint_recovers_from_transient_file_lock(self):
        import os
        replace = os.replace
        attempts = []
        def transient(source, target):
            attempts.append(target)
            if len(attempts) == 1:
                raise PermissionError("Temporary sync lock")
            replace(source, target)
        with tempfile.TemporaryDirectory() as directory, \
                patch("trading_lab.common.os.replace", side_effect=transient), \
                patch("trading_lab.common.time.sleep"):
            path = Path(directory) / "checkpoint.json"
            write(path, {"state": "saved"})
            self.assertEqual(read(path), {"state": "saved"})
            self.assertEqual(len(attempts), 2)

    def test_budget_refuses_request_before_network(self):
        # Construct without reading the user's actual credential or making a request.
        client = OpenRouter.__new__(OpenRouter)
        client.cfg = config()
        client.ledger = {"entries": {"prior": {"reserved": 4.0}}}
        with tempfile.TemporaryDirectory() as directory:
            client.folder = Path(directory)
            client.ledger_path = Path(directory) / "budget.json"
            with self.assertRaisesRegex(RuntimeError, "Budget stop"):
                client.call("unit-test", {}, "Return an object")
            self.assertFalse(client.ledger_path.exists())

    def test_unresolved_request_is_not_reissued(self):
        client = OpenRouter.__new__(OpenRouter)
        client.cfg = config()
        client.ledger = {"entries": {"prior": {"reserved": .2}, "complete": {"reserved": .3, "cost": .01}}}
        self.assertAlmostEqual(client.committed(), .21)


if __name__ == "__main__":
    unittest.main()
