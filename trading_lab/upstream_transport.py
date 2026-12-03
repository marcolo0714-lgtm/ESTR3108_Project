"""Budgeted, cached transport for upstream prompts, tools and embeddings.

No upstream SDK retries or network data tools are used. All paid calls share
the existing experiment ledger, including failures with uncertain billing.
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone

from .common import digest, now, read, write
from .llm import SYSTEM


class UpstreamTransport:
    def __init__(self, client):
        self.client = client
        self.logs = []
        self.prefix = ""

    def begin(self, name, stock, obs, portfolio):
        self.logs = []
        self.tool_rounds = {}
        self.prefix = f"{name}/{stock}/{obs['date']}"
        self.boundary = {"cutoff_utc": obs["cutoff_utc"], "portfolio": portfolio,
                         "execution": "next session open; long-only; no leverage",
                         "sources": "frozen OHLCV and headlines only; other sources unavailable"}

    def slot_for_request(self, cache_id):
        client = self.client
        approved = getattr(client, "resume_interrupted_cache_ids", set())
        prior = client.ledger["entries"].get(cache_id)
        if cache_id not in approved or not prior or prior.get("status") != "reserved" or prior.get("http_status") is not None:
            slot, cooldown = client.request_slot(cache_id)
            return slot, cooldown, None
        elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(prior["time"])).total_seconds()
        if elapsed <= 180:
            raise RuntimeError("Interrupted request is not stale; do not start overlapping calls")
        # Explicit CLI recovery only. The original uncertain reservation is never
        # deleted or discounted; the same cap funds both possible charges.
        recovery = digest({"cache_id": cache_id, "manual_interruption_resume": 1})
        slot, cooldown = client.request_slot(recovery)
        return slot, cooldown, cache_id

    def request(self, role, payload, embedding=False):
        client = self.client
        payload = dict(payload)
        prices = client.cfg["price_ceiling_per_million"]
        payload["provider"] = {"sort": "price", "require_parameters": True, "max_price": prices}
        if not embedding:
            payload["messages"] = [{"role": "system", "content": SYSTEM.replace(
                "Return one JSON object, no markdown. ", "") + "\n" + json.dumps(self.boundary)}] + payload["messages"]
            payload["max_tokens"] = client.cfg["max_completion_tokens"]
            payload["temperature"] = .2
            payload["usage"] = {"include": True}
            if payload["model"] != client.cfg["vision_model"]:
                payload["reasoning"] = {"enabled": False}
        encoded = json.dumps(payload, ensure_ascii=False).encode()
        # Images are token-bounded separately from their larger base64 encoding.
        text_payload = json.dumps(payload, ensure_ascii=False)
        import re
        text_payload = re.sub(r'data:image/[^;]+;base64,[A-Za-z0-9+/=]+', '[image]', text_payload)
        if len(text_payload.encode()) > client.cfg["max_input_bytes"]:
            raise RuntimeError("Upstream prompt exceeds configured byte limit; no silent truncation")
        cache_id = digest({"upstream_transport": 1, "embedding": embedding, "payload": payload})
        cache = client.folder / (cache_id + ".json")
        if cache.exists():
            record = read(cache)
        else:
            slot, cooldown, resume_of = self.slot_for_request(cache_id)
            image_count = encoded.count(b"data:image/")
            reserve = ((len(text_payload.encode()) + 10000 + 100000 * image_count) * prices["prompt"]
                       + (0 if embedding else client.cfg["max_completion_tokens"]) * prices["completion"]) / 1e6 + .002
            if client.committed() + reserve > client.cfg["budget_usd"]:
                raise RuntimeError("Budget stop: upstream request not scheduled")
            if cooldown:
                time.sleep(cooldown)
            entry = {"stage": self.prefix + "/" + role, "model": payload["model"], "run_id": client.cfg["run_id"],
                     "reserved": reserve, "status": "reserved", "time": now(), "cache_id": cache_id}
            if resume_of:
                entry["interruption_resume_of"] = resume_of
            client.ledger["entries"][slot] = entry
            write(client.ledger_path, client.ledger)
            try:
                response = client.session.post("https://openrouter.ai/api/v1/" +
                    ("embeddings" if embedding else "chat/completions"), json=payload, timeout=180)
            except Exception:
                raise RuntimeError("Upstream request interrupted; billing reservation retained") from None
            entry.update(http_status=response.status_code, response_at=now())
            if response.status_code != 200:
                entry["status"] = "http_error_reservation_retained"
                # Persist diagnostics without credentials, for review rather than paid retries.
                error_text = response.text.replace(client.key, "[REDACTED]")
                write(client.folder / (cache_id + ".error.json"), {
                    "cache_id": cache_id, "stage": entry["stage"], "model": payload["model"],
                    "http_status": response.status_code, "response_text": error_text[:12000],
                    "response_at": entry["response_at"]})
                write(client.ledger_path, client.ledger)
                raise RuntimeError(f"Upstream OpenRouter HTTP {response.status_code}; reservation retained")
            body = response.json()
            usage = body.get("usage", {})
            cost = usage.get("cost")
            if cost is not None and math.isfinite(float(cost)) and float(cost) >= 0:
                entry["cost"] = float(cost)
            entry.update(status="received", usage=usage)
            write(client.ledger_path, client.ledger)
            message = body.get("choices", [{}])[0].get("message", {}) if not embedding else {}
            content = message.get("content") or ""
            # Keep image hashes in the recorded prompt rather than large base64 data.
            recorded = json.loads(re.sub(r'data:image/[^;]+;base64,[A-Za-z0-9+/=]+',
                                         '[image:sha256=' + digest(payload) + ']', json.dumps(payload)))
            record = {"cache_id": cache_id, "ledger_entry_id": slot, "stage": entry["stage"],
                      "model": payload["model"], "provider": body.get("provider"), "created_at": now(),
                      "generation_id": body.get("id"), "usage": usage, "cost_usd": cost,
                      "prompt": {"context": self.boundary, "native_request": recorded},
                      "text": content, "output": {"summary": content}, "native_response": body}
            write(cache, record)
            print(f"  {entry['stage']}: saved; committed ${client.committed():.4f}", flush=True)
        # Cache identity follows the request, while the displayed stage belongs
        # to this replay's stock/date/node. Preserve the original creation stage.
        record = dict(record)
        if record["stage"] != self.prefix + "/" + role:
            record["origin_stage"] = record["stage"]
            record["stage"] = self.prefix + "/" + role
        if embedding:
            vectors = record["native_response"].get("data", [])
            record["output"] = {"kind": "Embedding API metadata", "text_count": len(vectors),
                                "dimensions": len(vectors[0]["embedding"]) if vectors else 0}
        self.logs.append(record)
        return record["native_response"]

    def completion(self, messages, role="native_completion", vision=False, tools=None):
        payload = {"model": self.client.cfg["vision_model" if vision else "text_model"], "messages": messages}
        if tools:
            payload["tools"] = tools
        return self.request(role, payload)["choices"][0]["message"]

    def embeddings(self, texts):
        single = isinstance(texts, str)
        body = self.request("embedding", {"model": self.client.cfg["embedding_model"],
                                          "input": [texts] if single else texts}, embedding=True)
        values = [row["embedding"] for row in sorted(body["data"], key=lambda row: row["index"])]
        if not values or any(len(v) != self.client.cfg["embedding_dimension"] for v in values):
            raise RuntimeError("Unexpected upstream embedding dimensions")
        return values[0] if single else values
