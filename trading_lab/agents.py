"""Compact educational adaptations; not the authors' original implementations.

FinMem: profile + three memory layers, decay/relevance, access-based promotion.
FinAgent: market intelligence + image observation + dual reflection + tools.
TradingAgents: specialist reports + bull/bear debate + trader + risk committee.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime

from .common import digest
from .simulator import validate_decision

DECISION = (
    'Return {"action":"BUY|SELL|HOLD", "target_fraction":0.0, '
    '"rationale":"concise evidence-based explanation", "evidence_ids":["provided news ID"], '
    '"risks":["specific risk"]}. target_fraction is desired invested fraction of this stock account, '
    'between 0 and 1, not a change in allocation. HOLD leaves holdings unchanged. '
    'BUY can only increase shares and SELL can only reduce shares. Do not invent news IDs. '
    'Execution occurs next session at its unknown opening price; no shorting or leverage.'
)
REPORT = ('Return {"summary":"concise report", "evidence_ids":["provided ID"], '
          '"uncertainties":["missing information"]}. Do not give a hidden reasoning transcript.')


def words(text):
    return Counter(re.findall(r"[a-z0-9]+", text.lower()))


def cosine(a, b):
    denominator = math.sqrt(sum(v*v for v in a.values()) * sum(v*v for v in b.values()))
    return sum(v*b.get(k, 0) for k, v in a.items())/denominator if denominator else 0.


def evidence_reference(value, obs, valid):
    """Resolve only exact headlines or verifiable rounded observation references."""
    if not isinstance(value, str):
        raise ValueError("Evidence reference must be a string")
    if value in valid:
        return value
    if value.startswith("news_id_") and value[8:] in valid:
        return value[8:]
    if value.startswith("observation.indicators:") and value.split(":", 1)[1] in obs["indicators"]:
        return value
    if value.startswith("indicators_") and value[len("indicators_"):] in obs["indicators"]:
        return "observation.indicators:" + value[len("indicators_"):]
    if value.startswith("observation.price_bars:") and any(b["date"] == value.split(":", 1)[1] for b in obs["price_bars"]):
        return value
    if value.startswith("observation.price_bars:"):
        parts = value.split(":")
        if len(parts) == 3 and any(b["date"] == parts[1] and parts[2] in b for b in obs["price_bars"]):
            return value
    volume = re.fullmatch(r"volume_(\d+)", value)
    if volume and obs["price_bars"] and obs["price_bars"][-1].get("volume") == int(volume[1]):
        return "observation.price_bars:" + obs["price_bars"][-1]["date"] + ":volume"
    if value.startswith("price_bars_"):
        day = value[len("price_bars_"):]
        if any(b["date"] == day for b in obs["price_bars"]):
            return "observation.price_bars:" + day
    for key, actual in obs["indicators"].items():
        alias = "rsi14" if key == "rsi14_ewm" else key
        match = re.fullmatch(re.escape(alias) + r"_(-?\d+(?:\.\d+)?)", value)
        if match:
            reported = match[1]
            digits = len(reported.split(".")[1]) if "." in reported else 0
            if abs(float(reported) - actual) <= .5 * 10**(-digits) + 1e-10:
                return "observation.indicators:" + key
    raise ValueError("Unrecognized evidence reference")


class LayeredMemory:
    def __init__(self):
        self.items = []

    def add(self, item_id, text, date, layer="shallow", importance=.5):
        if not any(m["id"] == item_id for m in self.items):
            self.items.append({"id": item_id, "text": text, "date": date,
                               "layer": layer, "importance": importance, "accesses": 0})

    def retrieve(self, query, day):
        query = words(query)
        selected = []
        for layer, decay in [("shallow", 3), ("middle", 10), ("deep", 30)]:
            scored = []
            for m in self.items:
                if m["layer"] != layer or m["date"] > day:
                    continue
                age = (datetime.fromisoformat(day)-datetime.fromisoformat(m["date"])).days
                score = cosine(query, words(m["text"])) + m["importance"] + math.exp(-age/decay)
                scored.append((score, m))
            for score, item in sorted(scored, key=lambda pair: pair[0], reverse=True)[:3]:
                selected.append({**item, "retrieval_score": score})
        for selected_item in selected:
            item = next(m for m in self.items if m["id"] == selected_item["id"])
            item["accesses"] += 1
            if item["accesses"] >= 4:
                item["layer"] = "deep"
            elif item["accesses"] >= 2 and item["layer"] == "shallow":
                item["layer"] = "middle"
        return selected


class Agents:
    def __init__(self, llm, cfg):
        self.llm, self.cfg = llm, cfg
        self.memories = {}
        self.histories = {}

    def decide(self, name, stock, obs, portfolio, chart_path):
        key = (name, stock)
        history = self.histories.setdefault(key, [])
        # All outcomes in history were executed and valued no later than this cutoff.
        if any(h["execution"]["valuation_date"] > obs["date"] for h in history):
            raise ValueError("Future outcome entered agent memory.")
        base = {"stock": stock, "observation": obs, "portfolio": portfolio,
                "past_decisions_and_observed_outcomes": history[-5:]}
        logs = []

        def call(role, context, task=REPORT, vision=False):
            record = self.llm.call(f"{name}/{stock}/{obs['date']}/{role}", context, task,
                                   image_path=chart_path if vision else None, vision=vision)
            logs.append(record)
            return record["output"]

        if name == "FinMem":
            memory = self.memories.setdefault(key, LayeredMemory())
            for a in obs["news"]:
                memory.add(a["id"], a["title"], a["first_seen_utc"][:10])
            retrieved = memory.retrieve(" ".join(a["title"] for a in obs["news"]), obs["date"])
            profile = {"role": "equity trader", "risk_preference": "balanced", "stock": stock}
            working = call("working_memory", {**base, "profile": profile, "retrieved_memory": retrieved},
                           "Summarize the current evidence and retrieved memories into a working-memory report. " + REPORT)
            decision = call("decision", {**base, "profile": profile, "working_memory": working,
                                          "retrieved_memory": retrieved}, DECISION)
            memory.add(digest([obs["date"], working])[:16], working.get("summary", str(working)),
                       obs["date"], "middle", .7)
            behaviour = {"profile": profile, "retrieved_memory": retrieved,
                         "memory_after": [dict(m) for m in memory.items]}
        elif name == "FinAgent":
            intelligence = call("market_intelligence", base,
                                "Summarize numerical and headline market intelligence, distinguishing fact from speculation. " + REPORT)
            visual = call("chart_observation", {"stock": stock, "cutoff": obs["cutoff_utc"]},
                          "Describe only visible candlestick/volume patterns, trends and uncertainty. " + REPORT, vision=True)
            low = call("low_level_reflection", {**base, "intelligence": intelligence, "chart": visual},
                       "Reflect on recent price movements versus available news and indicator signals. " + REPORT)
            high = call("high_level_reflection", {"stock": stock, "cutoff": obs["cutoff_utc"], "history": history[-5:]},
                        "Extract lessons from previously observed trading outcomes. If there are none, state that explicitly. " + REPORT)
            decision = call("tool_augmented_decision", {**base, "intelligence": intelligence,
                            "chart_observation": visual, "low_level_reflection": low, "high_level_reflection": high,
                            "tools": obs["indicators"]}, DECISION)
            behaviour = {"reflection_history": history[-5:], "tool_results": obs["indicators"],
                         "adaptation": "Configured vision model's chart description passed to the text model; recent-context retrieval replaces embedding retrieval."}
        elif name == "TradingAgents":
            reports = {}
            instructions = {
                "technical_analyst": "Analyze price history and calculated indicators.",
                "news_analyst": "Analyze timestamped headlines and event risks.",
                "fundamentals_analyst": "Identify absent financial statements/filings; do not invent valuation ratios or fundamentals.",
                "sentiment_analyst": "Assess headline tone only. Explicitly state that social-media data is absent."
            }
            for role, task in instructions.items():
                reports[role] = call(role, base, task + " " + REPORT)
            bull = call("bull_researcher", {**base, "reports": reports}, "Make the evidence-supported bullish case. " + REPORT)
            bear = call("bear_researcher", {**base, "reports": reports, "bull": bull},
                        "Challenge the bullish case and present downside risks. " + REPORT)
            plan = call("research_manager", {"reports": reports, "bull": bull, "bear": bear},
                        "Weigh both sides and produce a balanced investment plan. " + REPORT)
            proposed = call("trader", {**base, "investment_plan": plan}, DECISION)
            validate_decision(proposed)
            risk = {}
            for stance in ["aggressive", "conservative", "neutral"]:
                risk[stance] = call("risk_" + stance, {**base, "proposal": proposed, "research": plan,
                                                       "earlier_risk_views": dict(risk)},
                                    f"Evaluate the proposed trade from a {stance} risk perspective. " + REPORT)
            decision = call("portfolio_manager", {**base, "proposal": proposed, "risk_committee": risk}, DECISION)
            behaviour = {"research_rounds": 1, "risk_rounds": 1,
                         "missing_inputs": obs["missing_sources"]}
        else:
            raise ValueError("Unknown framework")
        validate_decision(decision)
        # IDs from past memory may be cited; require all citations to originate in supplied evidence.
        valid = {a["id"] for a in obs["news"]}
        if name == "FinMem":
            valid.update(m["id"] for m in retrieved)
        for old in history:
            valid.update(old["decision"].get("evidence_ids", []))
        try:
            resolved = [evidence_reference(i, obs, valid) for i in decision["evidence_ids"]]
        except ValueError:
            raise ValueError(f"Unrecognized evidence ID in {name}/{stock}/{obs['date']}; stopped for review.") from None
        if resolved != decision["evidence_ids"]:
            behaviour["evidence_reference_mapping"] = list(zip(decision["evidence_ids"], resolved))
            # Raw model output in logs/cache remains untouched.
            decision = {**decision, "evidence_ids": resolved}
        return decision, logs, behaviour

    def remember(self, name, stock, day, decision, execution):
        self.histories[(name, stock)].append({"date": day, "decision": decision, "execution": execution})
