"""TradingAgents tool implementation: only the current frozen observation."""
import json
import pandas as pd


class FrozenInterface:
    observation = None
    stock = None

    def __getattr__(self, name):
        def tool(*args, **kwargs):
            if self.observation is None:
                raise RuntimeError("Frozen tool not initialized")
            obs = self.observation
            # Every request returns data clipped to the runner's current cutoff.
            if "YFin" in name:
                return pd.DataFrame(obs["price_bars"]).to_csv(index=False)
            if "stock_stat" in name or "indicator" in name:
                from stockstats import StockDataFrame
                frame = StockDataFrame.retype(pd.DataFrame(obs["price_bars"]).set_index("date"))
                requested = kwargs.get("symbol") or kwargs.get("indicator")
                if not requested:
                    requested = next((v for v in args if isinstance(v, str) and v in
                        ["close_50_sma", "close_200_sma", "close_10_ema", "macd", "macds", "macdh", "rsi", "boll", "boll_ub", "boll_lb", "atr", "vwma"]), None)
                if requested:
                    if requested in ("close_200_sma", "close_50_sma") and len(frame) < int(requested.split("_")[1]):
                        return "Unavailable: insufficient historical sessions supplied for " + requested
                    try:
                        return frame[requested].tail(10).to_csv()
                    except (KeyError, ValueError):
                        return "Requested indicator unavailable in frozen history."
                return json.dumps(obs["indicators"])
            if "news" in name.lower() and not any(x in name.lower() for x in ["reddit", "global", "google"]):
                return json.dumps(obs["news"], ensure_ascii=False)
            return "Unavailable in this experiment: no historical filings, fundamentals, social media, insider or global-news feed was supplied. Do not infer missing facts."
        return tool


interface = FrozenInterface()
