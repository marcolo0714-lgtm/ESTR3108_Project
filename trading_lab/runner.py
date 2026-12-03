from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .agents import Agents
from .common import ROOT, config, digest, now, read, write
from .data import chart, connectivity, observation, prepare
from .llm import OpenRouter
from .simulator import execute, metrics


def run(cfg, dataset, llm, pilot=False):
    folder = ROOT / "runs" / cfg["run_id"]
    snapshot = folder / "config.json"
    if snapshot.exists() and read(snapshot) != cfg:
        raise RuntimeError("Run ID already belongs to another configuration. Choose a new run_id; spending ledger stays shared.")
    write(snapshot, cfg)
    write(folder / "dataset.json", dataset)
    write(folder / "status.json", {"state": "running_pilot" if pilot else "running", "updated_at": now()})
    if cfg["implementation"] == "upstream_modified":
        from .upstream_agents import UpstreamAgents
        agents = UpstreamAgents(llm, cfg)
    else:
        agents = Agents(llm, cfg)
    records = []
    curves = {name: {} for name in cfg["frameworks"]}
    benchmarks = {}
    stocks = list(cfg["stocks"])[:1] if pilot else list(cfg["stocks"])
    for stock in stocks:
        item = dataset["stocks"][stock]
        days = item["decision_days"][:1] if pilot else item["decision_days"]
        portfolios = {name: {"cash": cfg["initial_cash_per_stock"], "shares": 0} for name in cfg["frameworks"]}
        benchmark_portfolio = {"cash": cfg["initial_cash_per_stock"], "shares": 0}
        benchmarks[stock] = []
        for name in cfg["frameworks"]:
            curves[name][stock] = []
        for day in days:
            obs = observation(item, day, cfg)
            next_bar = next(b for b in item["bars"] if b["date"] > day)
            image = folder / "charts" / f"{stock}_{day}.png"
            chart(obs, stock, image)
            benchmark_decision = {"action": "BUY" if day == days[0] else "HOLD", "target_fraction": 1.,
                                  "rationale": "Fixed buy-and-hold benchmark", "evidence_ids": []}
            benchmark_portfolio, benchmark_fill = execute(benchmark_portfolio, benchmark_decision, next_bar, cfg)
            benchmarks[stock].append(benchmark_fill)
            for name in cfg["frameworks"]:
                print(f"{name}: {stock} decision {day} (execution {next_bar['date']})", flush=True)
                # Crucially no next_bar or future prices are passed to the model.
                decision, logs, behaviour = agents.decide(name, stock, obs, portfolios[name], image)
                portfolios[name], fill = execute(portfolios[name], decision, next_bar, cfg)
                agents.remember(name, stock, day, decision, fill)
                record = {"framework": name, "stock": stock, "decision_date": day,
                          "cutoff_utc": obs["cutoff_utc"], "observation": obs, "decision": decision,
                          "execution": fill, "behaviour": behaviour, "logs": logs,
                          "chart": str(image.relative_to(ROOT)).replace("\\", "/")}
                write(folder / "decisions" / f"{name}_{stock}_{day}.json", record)
                records.append(record)
                curves[name][stock].append(fill["equity"])
    if pilot:
        summary = {"state": "pilot_complete", "decisions": len(records), "cost_billed_or_reserved": llm.committed(),
                   "updated_at": now(), "note": "Full experiment not yet complete; no website generated."}
        write(folder / "pilot.json", summary)
        write(folder / "status.json", summary)
        print(summary, flush=True)
        return
    expected = len(stocks) * cfg["expected_days"] * len(cfg["frameworks"])
    if len(records) != expected:
        raise RuntimeError("Incomplete experiment; results publication blocked.")
    initial = cfg["initial_cash_per_stock"] * len(stocks)
    totals = {}
    for name in cfg["frameworks"]:
        aggregate = [sum(curves[name][s][i] for s in stocks) for i in range(cfg["expected_days"])]
        totals[name] = {"equity_curve": aggregate, "metrics": metrics(aggregate, initial),
                        "per_stock": {s: metrics(curves[name][s], cfg["initial_cash_per_stock"]) for s in stocks}}
    benchmark_curve = [sum(benchmarks[s][i]["equity"] for s in stocks) for i in range(cfg["expected_days"])]
    result = {"state": "complete", "completed_at": now(), "config": cfg, "dataset_hash": dataset["dataset_hash"],
              "limitations": dataset["limitations"], "records": records, "summary": totals,
              "benchmark": {"equity_curve": benchmark_curve, "metrics": metrics(benchmark_curve, initial),
                            "per_stock": benchmarks}, "api_billed_or_reserved_usd": llm.committed()}
    write(folder / "results.json", result)
    write(folder / "status.json", {"state": "complete", "updated_at": now(), "decision_count": expected})
    print(f"Completed {expected} decisions; billed/reserved ${llm.committed():.4f}.", flush=True)
    return folder / "results.json"


def main():
    # Windows redirected output may default to a code page that cannot print ROOT.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Recorded historical trading experiment; paid calls only with --pilot or --run.")
    parser.add_argument("command", choices=["check", "prepare", "pilot", "run"])
    parser.add_argument("--config", default="experiment.json", help="Experiment JSON path; defaults to experiment.json")
    parser.add_argument("--resume-interrupted", action="append", default=[], metavar="CACHE_ID",
                        help="Manually resume a named stale interrupted upstream request; retain its original reservation")
    args = parser.parse_args()
    cfg = config(args.config)
    status_path = ROOT / "runs" / cfg["run_id"] / "status.json"
    lock_path = ROOT / "runs" / ".runner.lock"
    lock = None
    try:
        if args.command in ("pilot", "run"):
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                lock = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(lock, str(os.getpid()).encode())
            except FileExistsError:
                raise RuntimeError("Another runner or stale lock exists. Check runs/.runner.lock before starting another paid process.") from None
        network = connectivity(cfg)
        report = {"checked_at": now(), "connectivity": network}
        write(ROOT / "runs" / "preflight.json", report)
        print(network, flush=True)
        if any(v != "DNS OK" for v in network.values()):
            raise RuntimeError("External network/DNS unavailable. Real experiment blocked; no paid calls scheduled.")
        llm = OpenRouter(cfg)
        llm.resume_interrupted_cache_ids = set(args.resume_interrupted)
        report["openrouter"] = llm.preflight()
        write(ROOT / "runs" / "preflight.json", report)
        if args.command == "check":
            print("Credential and model preflight passed. No generation calls made.")
            return 0
        if cfg.get("dataset_run_id"):
            path = ROOT / "runs" / cfg["dataset_run_id"] / "dataset.json"
            dataset = read(path)
            if set(dataset["stocks"]) != set(cfg["stocks"]):
                raise ValueError("Frozen dataset stock mismatch")
            for item in dataset["stocks"].values():
                if item["decision_days"][0] != cfg["decision_start"] or item["decision_days"][-1] != cfg["decision_end"]:
                    raise ValueError("Frozen dataset date mismatch")
        else:
            dataset, path = prepare(cfg)
        print(f"Prepared dataset: {path}", flush=True)
        if args.command == "prepare":
            return 0
        if args.command == "run":
            # Pilot and full run share exact call cache: no repeated payment for the pilot.
            run(cfg, dataset, llm, pilot=True)
        result = run(cfg, dataset, llm, pilot=args.command == "pilot")
        if result:
            print("Experiment succeeded. Results are ready for the website stage.", flush=True)
        return 0
    except Exception as exc:
        # Network library exceptions can include URLs; never print headers, payloads or credentials.
        message = str(exc) if isinstance(exc, (RuntimeError, ValueError)) else type(exc).__name__ + ": operation failed; inspect inputs/connectivity."
        write(status_path, {"state": "blocked", "reason": message, "updated_at": now(), "command": args.command})
        print("BLOCKED: " + message, file=sys.stderr, flush=True)
        return 1
    finally:
        if lock is not None:
            os.close(lock)
            lock_path.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
