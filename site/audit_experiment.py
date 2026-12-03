"""Independently replay a completed run's accounting and verify its evidence bounds."""
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from trading_lab.common import digest, read
from trading_lab.simulator import execute, metrics


def audit(config_path):
    cfg = read(ROOT / config_path)
    folder = ROOT / "runs" / cfg["run_id"]
    result, dataset = read(folder / "results.json"), read(folder / "dataset.json")
    assert result["state"] == "complete"
    claimed_hash = dataset["dataset_hash"]
    assert digest({k: v for k, v in dataset.items() if k != "dataset_hash"}) == claimed_hash
    assert result["dataset_hash"] == claimed_hash
    if cfg.get("dataset_run_id"):
        assert dataset == read(ROOT / "runs" / cfg["dataset_run_id"] / "dataset.json")
    records = result["records"]
    assert len(records) == len(cfg["stocks"]) * cfg["expected_days"] * len(cfg["frameworks"])
    keys = {(r["framework"], r["stock"], r["decision_date"]) for r in records}
    assert len(keys) == len(records)
    curves, benchmark = {}, {}

    def equal(actual, expected):
        if isinstance(expected, dict):
            assert set(actual) == set(expected)
            for key in expected:
                equal(actual[key], expected[key])
        elif isinstance(expected, (int, float)):
            assert math.isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-6), (actual, expected)
        else:
            assert actual == expected, (actual, expected)

    for stock, item in dataset["stocks"].items():
        for name in cfg["frameworks"]:
            portfolio = {"cash": cfg["initial_cash_per_stock"], "shares": 0}
            equities = []
            for day in item["decision_days"]:
                record = next(r for r in records if (r["framework"], r["stock"], r["decision_date"]) == (name, stock, day))
                obs = record["observation"]
                assert obs["date"] == day
                assert all(b["date"] <= day for b in obs["price_bars"])
                assert all(n["first_seen_utc"] <= record["cutoff_utc"] for n in obs["news"])
                assert all(h["execution"]["valuation_date"] <= day for h in record["behaviour"].get("past_decisions_and_observed_outcomes", []))
                if cfg["implementation"] == "upstream_modified":
                    assert record["behaviour"]["implementation"] == "upstream_modified"
                    assert all(log["model"] in (cfg["text_model"], cfg["vision_model"], cfg["embedding_model"]) for log in record["logs"])
                    assert all(log["stage"].startswith(f"{name}/{stock}/{day}/") for log in record["logs"])
                    if record["decision"].get("origin") == "native_validation_fallback":
                        assert name == "FinMem" and record["decision"]["action"] == "HOLD"
                        assert record["behaviour"]["native_state"]["validation_fallback"]
                        attempts = [log["validation"] for log in record["logs"] if log.get("validation")]
                        assert len(attempts) == 2 and all(not attempt["passed"] for attempt in attempts)
                        assert record["execution"]["filled_quantity"] == 0
                bar = next(b for b in item["bars"] if b["date"] > day)
                portfolio, fill = execute(portfolio, record["decision"], bar, cfg)
                equal(record["execution"], fill)
                equities.append(fill["equity"])
            equal(result["summary"][name]["per_stock"][stock], metrics(equities, cfg["initial_cash_per_stock"]))
            curves[name, stock] = equities
        portfolio = {"cash": cfg["initial_cash_per_stock"], "shares": 0}
        benchmark[stock] = []
        for i, day in enumerate(item["decision_days"]):
            decision = {"action": "BUY" if i == 0 else "HOLD", "target_fraction": 1., "rationale": "Audit benchmark", "evidence_ids": []}
            bar = next(b for b in item["bars"] if b["date"] > day)
            portfolio, fill = execute(portfolio, decision, bar, cfg)
            equal(result["benchmark"]["per_stock"][stock][i], fill)
            benchmark[stock].append(fill["equity"])
    initial = cfg["initial_cash_per_stock"] * len(cfg["stocks"])
    for name in cfg["frameworks"]:
        curve = [sum(curves[name, stock][i] for stock in cfg["stocks"]) for i in range(cfg["expected_days"])]
        equal(result["summary"][name]["metrics"], metrics(curve, initial))
        equal(result["summary"][name]["equity_curve"], curve)
        print(name, dict(Counter(r["decision"]["action"] for r in records if r["framework"] == name)), result["summary"][name]["metrics"])
    curve = [sum(benchmark[stock][i] for stock in cfg["stocks"]) for i in range(cfg["expected_days"])]
    equal(result["benchmark"]["metrics"], metrics(curve, initial))
    equal(result["benchmark"]["equity_curve"], curve)
    assert sum(e.get("cost", e["reserved"]) for e in read(ROOT / "runs/budget.json")["entries"].values()) <= cfg["budget_usd"]
    print("PASS: frozen dataset hash, unique decisions, cutoff bounds, model IDs, every order/cost/dividend, equity curves, metrics and shared budget.")


if __name__ == "__main__":
    audit(sys.argv[1] if len(sys.argv) > 1 else "experiment_september_upstream.json")
