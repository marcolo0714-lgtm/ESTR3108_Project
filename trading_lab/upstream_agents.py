"""Adapters executing pinned authors' code with common data/accounting boundaries."""
from __future__ import annotations

import ast
import copy
import inspect
import json
import logging
import os
import runpy
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from .common import ROOT, read
from .simulator import validate_decision
from .upstream_transport import UpstreamTransport


def native_function(path, name, namespace):
    """Load an unchanged upstream function without importing its CLI/data loaders."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), namespace)
    return namespace[name]


class UpstreamAgents:
    def __init__(self, llm, cfg):
        self.llm, self.cfg = llm, cfg
        self.transport = UpstreamTransport(llm)
        self.instances = {}
        self.histories = {}
        self.sources = read(ROOT / "upstream_sources.json")
        from .upstream_runtime import configure
        configure()
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
        os.environ["ANONYMIZED_TELEMETRY"] = "false"
        for spec in self.sources.values():
            folder = ROOT / "vendor" / spec["directory"]
            if not (folder / ".trading_lab_pin.json").exists():
                raise RuntimeError("Run python -m trading_lab.upstream_setup before using upstream backends")
            sys.path.insert(0, str(folder))
        np.random.seed(42)

    def decide(self, name, stock, obs, portfolio, chart_path):
        history = self.histories.setdefault((name, stock), [])
        if any(h["execution"]["valuation_date"] > obs["date"] for h in history):
            raise ValueError("Future outcome entered upstream memory")
        self.transport.begin(name, stock, obs, portfolio)
        handler = {"TradingAgents": self.trading_agents, "FinMem": self.finmem, "FinAgent": self.finagent}[name]
        action, rationale, detail = handler(stock, obs, portfolio, chart_path, history)
        action = action.strip().upper()
        if action not in ("BUY", "SELL", "HOLD"):
            raise ValueError(f"Invalid native {name} action; no default HOLD substitution")
        # Native pipelines return categorical signals, not our former allocation schema.
        # One common deterministic mapping applies to all three upstream backends.
        decision = validate_decision({"action": action, "target_fraction": 1. if action == "BUY" else 0.,
            "rationale": rationale, "evidence_ids": [], "native_action": action,
            "origin": "native_validation_fallback" if detail.get("validation_fallback") else "model",
            "sizing_policy": "BUY targets 100%, SELL targets 0%; HOLD leaves holdings unchanged"})
        behaviour = {"implementation": "upstream_modified", "upstream": self.sources[name],
                     "native_state": detail, "past_decisions_and_observed_outcomes": history[-5:],
                     "citation_note": "Upstream prose/memory references retained in logs; no fabricated canonical citations."}
        return decision, list(self.transport.logs), behaviour

    def remember(self, name, stock, day, decision, fill):
        self.histories.setdefault((name, stock), []).append({"date": day, "decision": decision, "execution": fill})

    def finmem(self, stock, obs, portfolio, chart_path, history):
        import puppy.memorydb as memorydb
        from puppy.agent import LLMAgent
        from puppy.run_type import RunMode
        from puppy.chat import ChatOpenAICompatible
        transport = self.transport

        class Embedding:
            def __init__(self, **kwargs):
                pass
            def get_embedding_dimension(self):
                return self_outer.cfg["embedding_dimension"]
            def __call__(self, text):
                return np.asarray(transport.embeddings([text] if isinstance(text, str) else text), dtype=np.float32)

        self_outer = self
        memorydb.OpenAILongerThanContextEmb = Embedding
        # Use original agent construction but replace only its HTTP endpoint factory.
        def endpoint_factory(_):
            def endpoint(prompt, **kwargs):
                role = "reflection_schema_correction" if kwargs.get("validation_reask") else "reflection_decision"
                message = transport.completion([{"role": "user", "content": prompt}], role)
                return message["content"]
            def report_validation(passed, error):
                transport.logs[-1]["validation"] = {"passed": passed, "error": error}
            endpoint.report_validation = report_validation
            return endpoint
        ChatOpenAICompatible.guardrail_endpoint = endpoint_factory
        if ("FinMem", stock) not in self.instances:
            import toml
            config = toml.load(ROOT / "vendor/FinMem/config/tsla_gpt_config.toml")
            config["general"].update(trading_symbol=stock,
                character_string=f"You are an equity trader evaluating {stock}. Use only supplied historical evidence.")
            config["chat"].update(model=self.cfg["text_model"], end_point="https://openrouter.ai/api/v1/chat/completions")
            (ROOT / "data/04_model_output_log").mkdir(parents=True, exist_ok=True)
            agent = LLMAgent.from_config(config)
            if self.cfg.get("price_history_warmup"):
                # Prime only observed prices and zero pre-experiment positions.
                # Empty reflection entries mean no simulated training decisions.
                for bar in obs["price_bars"][:-1]:
                    prior_day = date.fromisoformat(bar["date"])
                    agent.portfolio.update_market_info(bar["close"], prior_day)
                    agent.portfolio.record_action({"direction": 0})
                    agent.portfolio.update_portfolio_series()
                    agent.reflection_result_series_dict[prior_day] = {}
            self.instances[("FinMem", stock)] = agent
        agent = self.instances[("FinMem", stock)]
        day = date.fromisoformat(obs["date"])
        headlines = [f"[{n['id']}] {n['first_seen_utc']}: {n['title']}" for n in obs["news"]]
        agent.step((day, obs["price_bars"][-1]["close"], None, None, headlines, None, False), RunMode.Test)
        output = agent.reflection_result_series_dict[day]
        # Unexpected empty/invalid results stop. The authors' explicit Guardrails
        # failure contract is accepted and marked separately from model decisions.
        if not output or output.get("investment_decision") not in ("buy", "sell", "hold"):
            raise RuntimeError("Native FinMem reflection failed; publication stopped")
        validation = next((log["validation"] for log in reversed(transport.logs) if "validation" in log), None)
        return output["investment_decision"], output["summary_reason"], {"reflection": output,
            "validation_fallback": bool(validation and validation["passed"] is False),
            "memory_counts": {layer: sum(len(x["score_memory"]) for x in getattr(agent.brain, layer).universe.values())
                              for layer in ["short_term_memory", "mid_term_memory", "long_term_memory", "reflection_memory"]},
            "cold_start": True, "price_history_warmup": bool(self.cfg.get("price_history_warmup")),
            "internal_unit_position": agent.portfolio.holding_shares}

    def trading_agents(self, stock, obs, portfolio, chart_path, history):
        from langchain_core.runnables import Runnable
        from langchain_core.runnables.config import ensure_config
        from langchain_core.messages import AIMessage, convert_to_messages, convert_to_openai_messages
        from langchain_core.utils.function_calling import convert_to_openai_tool
        from langgraph.prebuilt import ToolNode
        from tradingagents.graph.setup import GraphSetup
        from tradingagents.graph.conditional_logic import ConditionalLogic
        from tradingagents.graph.propagation import Propagator
        from tradingagents.graph.signal_processing import SignalProcessor
        from tradingagents.graph.reflection import Reflector
        from tradingagents.agents.utils.agent_utils import Toolkit
        from tradingagents.agents.utils.memory import FinancialSituationMemory
        from .upstream_frozen import interface
        transport = self.transport

        class Model(Runnable):
            def __init__(self, tools=None):
                self.tools = tools
            def bind_tools(self, tools, **kwargs):
                return Model([convert_to_openai_tool(t) for t in tools])
            def invoke(self, input, config=None, **kwargs):
                if hasattr(input, "to_messages"):
                    messages = input.to_messages()
                elif isinstance(input, str):
                    messages = convert_to_messages([("human", input)])
                else:
                    messages = convert_to_messages(input)
                role = ensure_config(config).get("metadata", {}).get("langgraph_node", "native_completion")
                if role == "native_completion":
                    for frame in inspect.stack():
                        if "component_type" in frame.frame.f_locals:
                            role = "Reflection " + str(frame.frame.f_locals["component_type"])
                            break
                        if frame.function == "process_signal":
                            role = "Signal extraction"
                            break
                native_messages = convert_to_openai_messages(messages)
                tools = self.tools
                if tools:
                    transport.tool_rounds[role] = transport.tool_rounds.get(role, 0) + 1
                    if transport.tool_rounds[role] > self_outer.cfg.get("max_tool_rounds", 2):
                        tools = None
                        native_messages.append({"role": "user", "content": "The tool budget for this analyst is exhausted. Finish the report now from the returned evidence, explicitly stating unavailable sources and uncertainty. No more tool requests are available."})
                message = transport.completion(native_messages, role, tools=tools)
                raw_tools = message.get("tool_calls", [])
                calls = [{"name": t["function"]["name"], "args": json.loads(t["function"]["arguments"]),
                          "id": t["id"], "type": "tool_call"} for t in raw_tools]
                return AIMessage(content=message.get("content") or "", tool_calls=calls,
                                 additional_kwargs={"tool_calls": raw_tools} if raw_tools else {})

        self_outer = self
        interface.observation, interface.stock = obs, stock
        if ("TradingAgents", stock) not in self.instances:
            model = Model()
            toolkit = Toolkit({"online_tools": False})
            # Original Chroma store and retrieval, routed embeddings; telemetry disabled.
            import chromadb
            from chromadb.config import Settings
            memories = []
            for role in ["bull", "bear", "trader", "invest", "risk"]:
                memory = FinancialSituationMemory.__new__(FinancialSituationMemory)
                memory.embedding = self.cfg["embedding_model"]
                client = chromadb.EphemeralClient(Settings(anonymized_telemetry=False))
                collection_name = f"lab_{self.cfg['run_id']}_{stock}_{role}"
                try:
                    client.delete_collection(collection_name)
                except Exception:
                    pass
                memory.situation_collection = client.create_collection(collection_name, embedding_function=None)
                memory.get_embedding = lambda text: transport.embeddings(text)
                memories.append(memory)
            tools = {
                "market": ToolNode([toolkit.get_YFin_data, toolkit.get_stockstats_indicators_report]),
                "social": ToolNode([toolkit.get_reddit_stock_info]),
                "news": ToolNode([toolkit.get_finnhub_news, toolkit.get_reddit_news, toolkit.get_google_news]),
                "fundamentals": ToolNode([toolkit.get_finnhub_company_insider_sentiment,
                    toolkit.get_finnhub_company_insider_transactions, toolkit.get_simfin_balance_sheet,
                    toolkit.get_simfin_cashflow, toolkit.get_simfin_income_stmt])}
            graph = GraphSetup(model, model, toolkit, tools, *memories, ConditionalLogic(1, 1)).setup_graph()
            self.instances[("TradingAgents", stock)] = {"graph": graph, "model": model, "memories": memories, "state": None}
        agent = self.instances[("TradingAgents", stock)]
        if agent["state"] is not None and history:
            # Update original reflection memories only once the preceding outcome is observable.
            previous = history[-1]["execution"]
            before = previous["portfolio_before"]
            initial = before["cash"] + before["shares"] * previous["reference_open"] + before.get("dividend_receivable", 0)
            observed_return = previous["equity"] / initial - 1
            reflector = Reflector(agent["model"])
            for method, memory in zip(["reflect_bull_researcher", "reflect_bear_researcher", "reflect_trader", "reflect_invest_judge", "reflect_risk_manager"], agent["memories"]):
                getattr(reflector, method)(agent["state"], observed_return, memory)
        state = Propagator().create_initial_state(stock, obs["date"])
        # Supply cutoff-safe evidence to the first analyst; later data access stays frozen.
        state["messages"] = [("human", stock + "\n" + json.dumps({"observation": obs, "portfolio": portfolio}))]
        final = agent["graph"].invoke(state, {"recursion_limit": 100})
        agent["state"] = final
        signal = SignalProcessor(agent["model"]).process_signal(final["final_trade_decision"])
        detail = {k: v for k, v in final.items() if k != "messages"}
        return signal, final["final_trade_decision"], detail

    def finagent(self, stock, obs, portfolio, chart_path, history):
        from mmengine import Config
        from finagent.registry import PROMPT
        from finagent.memory import MemoryInterface
        from finagent.query import DiverseQuery
        from finagent.asset import ASSET
        from finagent.tools import StrategyAgents
        from finagent.prompt import prepare_latest_market_intelligence_params, prepare_low_level_reflection_params, prepare_high_level_reflection_params
        from finagent.utils import read_resource_file
        import finagent.prompt
        transport = self.transport

        class Provider:
            def embed_query(self, text):
                return transport.embeddings(text)
            def create_completion(self, messages, model=None, **kwargs):
                vision = any(isinstance(m.get("content"), list) and any(c.get("type") == "image_url" for c in m["content"]) for m in messages)
                role = next((type(f.frame.f_locals["self"]).__name__ for f in inspect.stack()
                             if "self" in f.frame.f_locals and type(f.frame.f_locals["self"]).__name__.endswith("Trading")), "native_completion")
                message = transport.completion(messages, role, vision=vision)
                return message["content"], {}

        class Plots:
            def plot_kline(self, **kwargs):
                return str(chart_path)
            def plot_trading(self, **kwargs):
                # Previous outcomes are supplied as numbers; no screenshot of future results.
                return None

        def tools_params(state, info, params, strategy_agents=None, **kwargs):
            result = dict(params, guidance="Unavailable", sentiment="Unavailable")
            for n in range(1, 5):
                signals, explanations = strategy_agents.wrapper(n, state["price"].copy())
                result[f"strategy{n}"] = f"Signal: {signals[-1]}. {explanations[-1]}"
                result[f"trading_record{n}"] = "Unavailable: no pre-cutoff strategy training/performance record supplied."
            result["buy_and_hold_record"] = "Unavailable: future experiment returns are excluded."
            return result

        if ("FinAgent", stock) not in self.instances:
            cfg = Config.fromfile(str(ROOT / "vendor/FinAgent/configs/exp/trading/AAPL.py"))
            cfg.selected_asset = stock
            cfg.root = str(ROOT / "vendor/FinAgent")
            cfg.trader_preference = "aggressive_trader"  # original trading configuration
            # Preserve the native model split, replacing retired GPT model IDs.
            for role in ["latest_market_intelligence_summary", "past_market_intelligence_summary", "decision"]:
                cfg[role]["model"] = self.cfg["text_model"]
            for role in ["low_level_reflection", "high_level_reflection"]:
                cfg[role]["model"] = self.cfg["vision_model"]
            memory = MemoryInterface(root=str(ROOT), symbols=[stock], memory_path="memory", embedding_dim=self.cfg["embedding_dimension"],
                                     workdir="runs/" + self.cfg["run_id"] + "/native", tag=stock)
            provider = Provider()
            diverse = DiverseQuery(memory, provider, top_k=5)
            namespace = {"PROMPT": PROMPT, "ASSET": ASSET, "read_resource_file": read_resource_file,
                "prepared_tools_params": tools_params, "prepare_latest_market_intelligence_params": prepare_latest_market_intelligence_params,
                "prepare_low_level_reflection_params": prepare_low_level_reflection_params,
                "prepare_high_level_reflection_params": prepare_high_level_reflection_params}
            step = native_function(ROOT / "vendor/FinAgent/tools/main.py", "run_step", namespace)
            records = {k: [] for k in ["symbol", "day", "value", "cash", "position", "ret", "date", "price", "discount", "kline_path", "trading_path", "total_profit", "total_return", "action", "reasoning"]}
            self.instances[("FinAgent", stock)] = {"cfg": cfg, "memory": memory, "provider": provider, "diverse": diverse,
                                                   "step": step, "records": records}
            # Upstream metadata describe its old historical dataset. Only ticker/name are supplied here.
            ASSET.assets["asset_infos"][stock] = dict(companyName=self.cfg["stocks"][stock], symbol=stock,
                exchange="NASDAQ", sector="Unavailable", industry="Unavailable", description="No additional historical company profile supplied.")
        agent = self.instances[("FinAgent", stock)]
        price = pd.DataFrame(obs["price_bars"]).rename(columns={"date": "timestamp"})
        price["adj_close"] = price["close"]  # raw OHLCV; split-free supplied period
        price = price.set_index("timestamp")
        news = pd.DataFrame([{"timestamp": pd.Timestamp(n["first_seen_utc"]).tz_convert("America/New_York").strftime("%Y-%m-%d"),
                              "id": n["id"], "title": n["title"], "text": "Full article unavailable."} for n in obs["news"]],
                            columns=["timestamp", "id", "title", "text"]).set_index("timestamp")
        state = {"price": price, "news": news, "guidance": None, "sentiment": None, "economic": None}
        close = price["close"].iloc[-1]
        value = portfolio["cash"] + portfolio["shares"] * close + portfolio.get("dividend_receivable", 0)
        initial = self.cfg["initial_cash_per_stock"]
        info = dict(symbol=stock, asset_type="company", date=obs["date"], price=float(close), cash=portfolio["cash"],
            position=portfolio["shares"], value=value, total_profit=100 * (value / initial - 1), total_return=value / initial - 1,
            day=len(history), ret=0 if not history else value / history[-1]["execution"]["equity"] - 1, discount=1.)
        action = agent["step"](agent["cfg"], state, info, Plots(), agent["memory"], agent["provider"], agent["diverse"],
            StrategyAgents(), str(ROOT / "runs" / self.cfg["run_id"] / "native" / stock), agent["records"], "valid")
        public_records = {k: copy.deepcopy(v) for k, v in agent["records"].items() if k not in ("kline_path", "trading_path")}
        return action, agent["records"]["reasoning"][-1], {"records": public_records,
            "native_workflow": "tools/main.py:run_step; original five prompt stages, FAISS memory, DiverseQuery and strategy tools",
            "missing_inputs": ["trained strategy performance", "trading history chart", "guidance", "social sentiment", "full articles"]}
