"""Pipeline tests use explicitly synthetic fixtures in temporary directories only."""
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from trading_lab.common import config, read
from trading_lab.runner import run


class FixtureLLM:
    def __init__(self):
        self.calls = []

    def committed(self):
        return 0.

    def call(self, stage, context, instruction, image_path=None, vision=False):
        self.calls.append(stage)
        day = stage.split("/")[2]
        for historical in context.get("past_decisions_and_observed_outcomes", context.get("history", [])):
            if historical["execution"]["valuation_date"] > day:
                raise AssertionError("Future outcome leaked into model context")
        observation = context.get("observation", {})
        if any(b["date"] > day for b in observation.get("price_bars", [])):
            raise AssertionError("Future price leaked into model context")
        return {"stage": stage, "model": "OFFLINE_TEST_FIXTURE", "cost_usd": 0,
                "output": {"summary": "Synthetic test fixture, not an experiment result",
                           "action": "BUY", "target_fraction": .5,
                           "rationale": "Synthetic unit test only", "evidence_ids": [], "risks": []}}


class RunnerTests(unittest.TestCase):
    def dataset(self, cfg):
        bars = []
        day = date(2026, 9, 1)
        while day <= date(2026, 11, 23):
            if day.weekday() < 5:
                price = 100 + len(bars)*.1
                bars.append({"date": day.isoformat(), "open": price, "close": price+.2,
                             "high": price+.3, "low": price-.1, "volume": 1000})
            day += timedelta(days=1)
        days = [b["date"] for b in bars if cfg["decision_start"] <= b["date"] <= cfg["decision_end"]]
        return {"dataset_hash": "SYNTHETIC_TEST_ONLY", "limitations": ["Synthetic offline test fixture"],
                "stocks": {s: {"bars": bars, "news": [], "decision_days": days} for s in cfg["stocks"]}}

    def test_complete_pipeline_has_45_decisions_and_matching_benchmark_dates(self):
        cfg = config()
        fake = FixtureLLM()
        with tempfile.TemporaryDirectory() as tmp, patch("trading_lab.runner.ROOT", Path(tmp)), \
             patch("trading_lab.runner.chart"):
            with patch("builtins.print"):
                output = run(cfg, self.dataset(cfg), fake)
            result = read(output)
            self.assertEqual(result["state"], "complete")
            self.assertEqual(len(result["records"]), 45)
            self.assertEqual(len(fake.calls), 15 * (2 + 5 + 12))
            for record in result["records"]:
                self.assertLess(record["decision_date"], record["execution"]["execution_date"])
                self.assertGreaterEqual(record["execution"]["portfolio_after"]["cash"], 0)
            self.assertEqual(result["records"][-1]["execution"]["valuation_date"], "2026-11-23")
            for name in cfg["frameworks"]:
                self.assertEqual(len(result["summary"][name]["equity_curve"]), 5)
                self.assertAlmostEqual(result["summary"][name]["metrics"]["initial_equity"], 100000)

    def test_pilot_does_not_publish_complete_results(self):
        cfg = config()
        with tempfile.TemporaryDirectory() as tmp, patch("trading_lab.runner.ROOT", Path(tmp)), \
             patch("trading_lab.runner.chart"), patch("builtins.print"):
            run(cfg, self.dataset(cfg), FixtureLLM(), pilot=True)
            folder = Path(tmp) / "runs" / cfg["run_id"]
            self.assertEqual(read(folder / "pilot.json")["decisions"], 3)
            self.assertFalse((folder / "results.json").exists())

    def test_api_failure_cannot_publish_results(self):
        cfg = config()
        fake = FixtureLLM()
        with tempfile.TemporaryDirectory() as tmp, patch("trading_lab.runner.ROOT", Path(tmp)), \
             patch("trading_lab.runner.chart"), patch("builtins.print"), \
             patch.object(fake, "call", side_effect=RuntimeError("Offline fixture failure")):
            with self.assertRaises(RuntimeError):
                run(cfg, self.dataset(cfg), fake)
            self.assertFalse((Path(tmp) / "runs" / cfg["run_id"] / "results.json").exists())


if __name__ == "__main__":
    unittest.main()
