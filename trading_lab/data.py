"""Fetch real OHLCV and GDELT headlines. Never fabricate missing inputs."""
from __future__ import annotations

import hashlib
import os
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlparse, parse_qs

import pandas as pd
import requests
import yfinance as yf
from dotenv import load_dotenv

from .common import ROOT, digest, now, read, write

HOSTS = ["openrouter.ai", "query1.finance.yahoo.com", "api.gdeltproject.org"]


def connectivity(cfg=None):
    import socket
    result = {}
    provider = (cfg or {}).get("news_provider", "gdelt")
    news_host = {"alpha_vantage": "www.alphavantage.co", "massive": "api.massive.com"}.get(provider, HOSTS[2])
    hosts = HOSTS[:2] + [news_host]
    for host in hosts:
        try:
            socket.getaddrinfo(host, 443)
            result[host] = "DNS OK"
        except OSError:
            result[host] = "DNS unavailable"
    return result


def cutoff(date):
    return datetime.fromisoformat(date + "T16:00:00").replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


def parse_seen(value):
    return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


def _request_json(url, params, provider):
    # Never include exception URLs or response bodies: Alpha Vantage URLs contain keys.
    for attempt in range(3):
        delay = 5 * (attempt + 1)
        try:
            resp = requests.get(url, params=params, timeout=60)
            if resp.status_code != 200:
                reason = f"HTTP {resp.status_code}"
                retry = resp.status_code in (429, 500, 502, 503, 504)
                if resp.status_code == 429:
                    delay = 30 * (attempt + 1)
                    try:
                        delay = max(delay, min(60, float(resp.headers.get("Retry-After", 0))))
                    except (TypeError, ValueError):
                        pass
            else:
                try:
                    return resp.json()
                except ValueError:
                    reason, retry = "HTTP 200 with a non-JSON response", True
        except requests.RequestException as exc:
            reason, retry = type(exc).__name__, True
        if not retry or attempt == 2:
            raise RuntimeError(f"{provider} request failed: {reason}; no substitute news generated.") from None
        print(f"{provider}: {reason}; retrying in {delay:g}s ({attempt + 2}/3) ...", flush=True)
        time.sleep(delay)


def _news(stock, company, start, end, cfg):
    provider = cfg.get("news_provider", "gdelt")
    if provider == "massive":
        return _massive_news(stock, start, end)
    if provider == "alpha_vantage":
        return _alpha_news(stock, start, end)
    if provider not in ("gdelt", "auto"):
        raise ValueError("news_provider must be massive, gdelt, alpha_vantage, or auto")
    try:
        return _gdelt_news(stock, company, start, end, cfg)
    except RuntimeError as exc:
        if provider != "auto":
            raise
        print(f"{exc} Trying Alpha Vantage for {stock} ...", flush=True)
        return _alpha_news(stock, start, end)


def _massive_news(stock, start, end):
    load_dotenv(ROOT / ".env")
    key = os.getenv("MASSIVE_API_KEY") or os.getenv("massive_api_key") or os.getenv("POLYGON_API_KEY")
    begin = start.replace(tzinfo=timezone.utc)
    until = (end + timedelta(days=1)).replace(tzinfo=timezone.utc)
    params = {"ticker": stock, "published_utc.gte": begin.isoformat(),
              "published_utc.lt": until.isoformat(), "sort": "published_utc", "order": "asc", "limit": 1000}
    records, cursors = {}, set()
    for page in range(100):
        path = ROOT / "data" / "raw" / "massive" / (digest(params) + ".json")
        if path.exists():
            raw = read(path)
        else:
            if not key:
                raise RuntimeError("Massive needs MASSIVE_API_KEY in .env.")
            print(f"Downloading Massive {stock} news page {page + 1} ...", flush=True)
            body = _request_json("https://api.massive.com/v2/reference/news", {**params, "apiKey": key}, "Massive")
            if not isinstance(body, dict) or not isinstance(body.get("results"), list) or body.get("status") not in ("OK", "DELAYED"):
                raise RuntimeError("Massive returned no valid news results. Check key and historical news entitlement.")
            cursor = None
            if body.get("next_url"):
                next_url = urlparse(body["next_url"])
                if next_url.scheme != "https" or next_url.hostname != "api.massive.com" or next_url.path != "/v2/reference/news":
                    raise RuntimeError("Unexpected Massive pagination URL; stopped before sending credentials.")
                cursor = parse_qs(next_url.query).get("cursor", [None])[0]
                if not cursor:
                    raise RuntimeError("Massive pagination URL has no cursor.")
            raw = {"retrieved_at": now(), "params": params, "next_cursor": cursor,
                   "articles": [{k: a.get(k) for k in ("title", "article_url", "published_utc", "publisher", "tickers")}
                                for a in body["results"] if isinstance(a, dict)]}
            write(path, raw)
            # Keep requests below the free plan's five-per-minute allowance.
            time.sleep(13)
        for article in raw["articles"]:
            try:
                published = datetime.fromisoformat(article["published_utc"].replace("Z", "+00:00"))
                if published.tzinfo is None:
                    continue
                published = published.astimezone(timezone.utc)
            except (ValueError, TypeError, KeyError, AttributeError):
                continue
            title, url = article.get("title"), article.get("article_url")
            if not isinstance(title, str) or not title.strip() or not isinstance(url, str) or not url.startswith(("https://", "http://")):
                continue
            if stock not in (article.get("tickers") or []) or not begin <= published < until:
                continue
            records[url] = {"id": hashlib.sha256(url.encode()).hexdigest()[:16], "title": title.strip(),
                            "url": url, "source": (article.get("publisher") or {}).get("name"),
                            "provider": "massive", "first_seen_utc": published.isoformat(),
                            "publication_time": published.isoformat(), "text": None, "input_type": "headline_only",
                            "timestamp_basis": "Massive reported publication time (UTC); not verified availability time"}
        cursor = raw.get("next_cursor")
        if not cursor:
            return sorted(records.values(), key=lambda a: a["first_seen_utc"])
        if cursor in cursors:
            raise RuntimeError("Massive repeated a pagination cursor; dataset incomplete.")
        cursors.add(cursor)
        params = {"cursor": cursor}
    raise RuntimeError("Massive pagination exceeded 100 pages; dataset incomplete.")


def _alpha_news(stock, start, end):
    load_dotenv(ROOT / ".env")
    key = (os.getenv("ALPHAVANTAGE_API_KEY") or os.getenv("ALPHA_VANTAGE_API_KEY")
           or os.getenv("alpha_vantage_api_key"))
    params = {"function": "NEWS_SENTIMENT", "tickers": stock, "sort": "LATEST", "limit": 1000,
              "time_from": start.strftime("%Y%m%dT%H%M"),
              "time_to": (end + timedelta(days=1)).strftime("%Y%m%dT%H%M")}
    path = ROOT / "data" / "raw" / "alpha_vantage" / (digest(params) + ".json")
    if path.exists():
        raw = read(path)
    else:
        if not key:
            raise RuntimeError("Alpha Vantage needs ALPHAVANTAGE_API_KEY in .env (NEWS_SENTIMENT access required).")
        print(f"Downloading Alpha Vantage news for {stock} ...", flush=True)
        body = _request_json("https://www.alphavantage.co/query", {**params, "apikey": key}, "Alpha Vantage")
        if not isinstance(body, dict) or not isinstance(body.get("feed"), list):
            fields = [k for k in ("Information", "Note", "Error Message") if isinstance(body, dict) and k in body]
            raise RuntimeError("Alpha Vantage returned no news feed" +
                               (f" ({', '.join(fields)})" if fields else "") +
                               ". Check API key, NEWS_SENTIMENT entitlement and request quota; no model calls made.")
        if len(body["feed"]) >= params["limit"]:
            raise RuntimeError("Alpha Vantage news hit the 1000-article limit. Narrow the news window before proceeding.")
        # Preserve headline evidence only, excluding retrospective sentiment and summaries.
        raw = {"retrieved_at": now(), "params": params,
               "body": {"feed": [{k: a.get(k) for k in ("title", "url", "source", "time_published")}
                                  for a in body["feed"] if isinstance(a, dict)]}}
        write(path, raw)
    records = {}
    for article in raw["body"]["feed"]:
        try:
            published = datetime.strptime(article["time_published"], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
        except (ValueError, KeyError, TypeError):
            continue
        title, url = article.get("title"), article.get("url")
        if not isinstance(title, str) or not title.strip() or not isinstance(url, str) or not url.startswith(("https://", "http://")):
            continue
        if not start.replace(tzinfo=timezone.utc) <= published < (end + timedelta(days=1)).replace(tzinfo=timezone.utc):
            continue
        records[url] = {"id": hashlib.sha256(url.encode()).hexdigest()[:16], "title": title.strip(),
                        "url": url, "source": article.get("source"), "provider": "alpha_vantage",
                        "first_seen_utc": published.isoformat(), "publication_time": published.isoformat(),
                        "text": None, "input_type": "headline_only",
                        "timestamp_basis": "Alpha Vantage reported publication time (UTC); not verified availability time"}
    return sorted(records.values(), key=lambda a: a["first_seen_utc"])


def _gdelt_news(stock, company, start, end, cfg):
    records = []
    raw_dir = ROOT / "data" / "raw" / "gdelt"
    day = start
    while day <= end:
        after = day + timedelta(days=1)
        params = {"query": f'("{company}" OR "{stock}") sourcelang:english',
                  "mode": "ArtList", "format": "json", "maxrecords": 250, "sort": "DateAsc",
                  "startdatetime": day.strftime("%Y%m%d000000"),
                  "enddatetime": after.strftime("%Y%m%d000000")}
        path = raw_dir / (digest(params) + ".json")
        if path.exists():
            raw = read(path)
        else:
            print(f"Downloading GDELT {stock} {day.date()} ...", flush=True)
            body = _request_json("https://api.gdeltproject.org/api/v2/doc/doc", params, "GDELT")
            if not isinstance(body, dict) or "articles" not in body:
                raise RuntimeError("GDELT response has no article list. Check date window and API availability.")
            raw = {"retrieved_at": now(), "params": params, "body": body}
            write(path, raw)
            time.sleep(6)
        for article in raw["body"]["articles"]:
            try:
                seen = parse_seen(article["seendate"])
            except (ValueError, KeyError):
                continue
            url, title = article.get("url", ""), article.get("title", "").strip()
            if not title or not url.startswith(("https://", "http://")):
                continue
            records.append({"id": hashlib.sha256(url.encode()).hexdigest()[:16],
                            "title": title, "url": url, "source": article.get("domain"),
                            "first_seen_utc": seen.isoformat(), "publication_time": None,
                            "text": None, "input_type": "headline_only",
                            "timestamp_basis": "GDELT first seen; not independently verified publication time"})
        day = after
    unique = {a["url"]: a for a in sorted(records, key=lambda a: a["first_seen_utc"], reverse=True)}
    return sorted(unique.values(), key=lambda a: a["first_seen_utc"])


def prepare(cfg):
    fingerprint = digest(cfg)
    target = ROOT / "data" / "prepared" / (fingerprint + ".json")
    if target.exists():
        return read(target), target
    start = datetime.fromisoformat(cfg["decision_start"])
    end = datetime.fromisoformat(cfg["decision_end"])
    age = (datetime.now(timezone.utc).date() - (start - timedelta(days=cfg["news_history_days"])).date()).days
    if age > 90 and cfg.get("news_provider", "gdelt") == "gdelt":
        raise RuntimeError("Configured news window is older than 90 days. Choose a recent week or supply an archived prepared dataset.")
    if end.date() >= datetime.now(timezone.utc).date():
        raise RuntimeError("Experiment must use completed historical sessions.")
    dataset = {"config_hash": fingerprint, "prepared_at": now(), "stocks": {},
               "sources": {"prices": "Yahoo Finance via yfinance; auto_adjust=False",
                           "news": cfg.get("news_provider", "gdelt") + "; headlines only; inspect each timestamp_basis"},
               "limitations": ["Headlines are not full articles and may have been revised after first observation.",
                               "Provider-reported first-seen/publication timestamps do not establish historical availability.",
                               "LLM pretraining may contain subsequent market outcomes.",
                               "No historical filings, accounting fundamentals or social media supplied."]}
    all_days = None
    for stock, company in cfg["stocks"].items():
        print(f"Downloading Yahoo daily bars for {stock} ...", flush=True)
        price_path = ROOT / "data" / "raw" / f"{stock}_{cfg['decision_start']}_{cfg['decision_end']}_{cfg['price_history_days']}.json"
        if price_path.exists():
            bars = read(price_path)["bars"]
        else:
            frame = yf.Ticker(stock).history(start=(start - timedelta(days=cfg["price_history_days"])).date().isoformat(),
                                             end=(end + timedelta(days=10)).date().isoformat(),
                                             interval="1d", auto_adjust=False, actions=True, raise_errors=True)
            if frame.empty:
                raise RuntimeError(f"No prices returned for {stock}.")
            bars = []
            for date, row in frame.iterrows():
                if any(pd.isna(row[k]) or float(row[k]) <= 0 for k in ["Open", "High", "Low", "Close"]):
                    raise RuntimeError(f"Invalid bar for {stock} {date}")
                bars.append({"date": date.date().isoformat(), "open": float(row["Open"]),
                             "high": float(row["High"]), "low": float(row["Low"]), "close": float(row["Close"]),
                             "volume": int(row["Volume"]), "dividends": float(row.get("Dividends", 0)),
                             "splits": float(row.get("Stock Splits", 0))})
            write(price_path, {"retrieved_at": now(), "bars": bars})
        days = [b["date"] for b in bars if cfg["decision_start"] <= b["date"] <= cfg["decision_end"]]
        if len(days) != cfg["expected_days"]:
            raise RuntimeError(f"Expected {cfg['expected_days']} completed trading sessions for {stock}; found {len(days)}.")
        if all_days is not None and all_days != days:
            raise RuntimeError("Stocks do not share the same trading sessions.")
        all_days = days
        next_bars = [b for b in bars if b["date"] > days[-1]]
        if not next_bars:
            raise RuntimeError("No next-session execution/valuation bar after the final decision.")
        settlement = next_bars[0]["date"]
        for b in bars:
            if days[0] <= b["date"] <= settlement and b["splits"]:
                raise RuntimeError(f"Stock split in {stock}'s evaluation window. Choose a different week; "
                                   "this small simulator does not model splits.")
        if len([b for b in bars if b["date"] < days[0]]) < 30:
            raise RuntimeError("At least 30 preceding price sessions required for indicators.")
        news = _news(stock, company, start - timedelta(days=cfg["news_history_days"]), end, cfg)
        usable = [a for a in news if a["first_seen_utc"] <= cutoff(days[-1]).isoformat()]
        if len(usable) < cfg["minimum_news_per_stock"]:
            raise RuntimeError(f"Insufficient news for {stock}: {len(usable)} headlines. No artificial news substituted.")
        dataset["stocks"][stock] = {"company": company, "bars": bars, "news": usable,
                                     "decision_days": days, "settlement_date": settlement}
    dataset["dataset_hash"] = digest(dataset)
    write(target, dataset)
    return dataset, target


def observation(item, day, cfg):
    bars = [b for b in item["bars"] if b["date"] <= day][-60:]
    prices = pd.Series([b["close"] for b in bars], dtype=float)
    delta = prices.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean().iloc[-1]
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean().iloc[-1]
    rsi = (100 - 100 / (1 + gain/loss)) if loss else (100 if gain else 50)
    macd = prices.ewm(span=12, adjust=False).mean() - prices.ewm(span=26, adjust=False).mean()
    end = cutoff(day)
    begin = end - timedelta(days=cfg["news_history_days"])
    candidates = [a for a in item["news"] if begin.isoformat() <= a["first_seen_utc"] <= end.isoformat()]
    news = candidates[-cfg["news_per_day"]:]
    return {"date": day, "cutoff_utc": end.isoformat(), "price_bars": bars[-30:], "news": news,
            "indicators": {"sma5": float(prices.tail(5).mean()), "sma20": float(prices.tail(20).mean()),
                           "rsi14_ewm": float(rsi), "macd": float(macd.iloc[-1]),
                           "macd_signal": float(macd.ewm(span=9, adjust=False).mean().iloc[-1]),
                           "return_5_sessions": float(prices.iloc[-1]/prices.iloc[-6]-1)},
            "missing_sources": ["historical accounting statements", "social sentiment", "full article text"]}


def chart(observation, stock, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, (ax, vol) = plt.subplots(2, 1, figsize=(8, 5), sharex=True, gridspec_kw={"height_ratios": [3, 1]})
    for i, b in enumerate(observation["price_bars"]):
        color = "#13805e" if b["close"] >= b["open"] else "#bb3943"
        ax.vlines(i, b["low"], b["high"], color=color)
        ax.add_patch(Rectangle((i-.3, min(b["open"], b["close"])), .6,
                               max(abs(b["close"]-b["open"]), .001), color=color))
        vol.bar(i, b["volume"], color=color)
    bars = observation["price_bars"]
    ticks = list(range(0, len(bars), 5))
    vol.set_xticks(ticks, [bars[i]["date"][5:] for i in ticks])
    ax.set_title(f"{stock} — information through {observation['date']} close")
    ax.set_ylabel("USD"); vol.set_ylabel("Volume")
    ax.autoscale_view(); fig.tight_layout(); fig.savefig(path, dpi=120); plt.close(fig)
