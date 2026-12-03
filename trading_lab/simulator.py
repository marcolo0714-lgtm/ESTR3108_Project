"""Long-only, whole-share trading with next-open execution and explicit costs."""
from __future__ import annotations

import math


def validate_decision(value):
    if not isinstance(value, dict):
        raise ValueError("Decision must be an object.")
    if value.get("action") not in ("BUY", "SELL", "HOLD"):
        raise ValueError("Decision action must be BUY/SELL/HOLD.")
    fraction = value.get("target_fraction")
    if isinstance(fraction, bool) or not isinstance(fraction, (int, float)) or not math.isfinite(fraction) or not 0 <= fraction <= 1:
        raise ValueError("target_fraction must be a finite number between 0 and 1.")
    if not isinstance(value.get("rationale"), str) or not value["rationale"].strip():
        raise ValueError("A stated rationale is required.")
    if not isinstance(value.get("evidence_ids"), list):
        raise ValueError("evidence_ids must be a list (possibly empty).")
    return value


def execute(portfolio, decision, bar, cfg):
    validate_decision(decision)
    before = dict(portfolio)
    cash, shares = before["cash"], before["shares"]
    if bar.get("splits", 0):
        raise ValueError("Stock splits are not supported by this simulator.")
    dividend = float(bar.get("dividends", 0))
    if not math.isfinite(dividend) or dividend < 0:
        raise ValueError("Invalid cash dividend.")
    dividend_accrual = shares * dividend
    receivable = before.get("dividend_receivable", 0.) + dividend_accrual
    opening_equity = cash + shares * bar["open"]
    fee_rate, slip = cfg["fee_bps"]/10000, cfg["slippage_bps"]/10000
    desired_shares = math.floor(opening_equity * decision["target_fraction"] / bar["open"])
    qty, price, fee = 0, bar["open"], 0.
    if decision["action"] == "BUY":
        price *= 1 + slip
        affordable = math.floor(cash / (price * (1 + fee_rate)))
        qty = min(max(0, desired_shares - shares), affordable)
    elif decision["action"] == "SELL":
        price *= 1 - slip
        qty = -min(shares, max(0, shares - desired_shares))
    fee = abs(qty) * price * fee_rate
    cash = cash - qty * price - fee
    shares += qty
    if cash < -1e-7 or shares < 0:
        raise ValueError("Simulator invariant failed: negative cash or shares.")
    result = {"cash": max(0., cash), "shares": shares}
    if receivable:
        result["dividend_receivable"] = receivable
    return result, {"execution_date": bar["date"], "reference_open": bar["open"],
                    "dividend_per_share": dividend, "dividend_accrual": dividend_accrual,
                    "dividend_receivable": receivable,
                    "filled_quantity": qty, "fill_price": price if qty else None,
                    "fee": fee, "portfolio_before": before, "portfolio_after": result,
                    "valuation_date": bar["date"], "valuation_close": bar["close"],
                    "equity": cash + shares * bar["close"] + receivable,
                    "fill_note": "Filled at next open with costs" if qty else "No fill: HOLD, target already met, or insufficient cash/shares"}


def metrics(equities, initial):
    peak = initial
    maximum_drawdown = 0.
    for equity in equities:
        peak = max(peak, equity)
        maximum_drawdown = max(maximum_drawdown, (peak-equity)/peak)
    return {"initial_equity": initial, "final_equity": equities[-1],
            "return_pct": 100*(equities[-1]/initial-1),
            "max_drawdown_pct": 100*maximum_drawdown}
