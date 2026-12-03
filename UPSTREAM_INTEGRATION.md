# Upstream integration checkpoint

The full September 21-25 experiment is complete under
`september_21_25_authors_qwen_bounded`: 45 decision records, 840 API stages,
and one explicitly labelled native validation fallback. All accounting and
information-cutoff checks passed. The website includes this run by default,
retaining the two earlier compact runs.

Automatic approval review rejected native initialization because it observed an
unexpected Visual Studio telemetry request with an unverified payload. Removing
Chroma's unused default ONNX initializer did not resolve the observed block. The user subsequently authorized another initialization attempt, and all native
imports succeeded with ONNX absent. The source of the telemetry remains unverified.

## Sources and runtime

`upstream_sources.json` pins all three authors' repositories to exact commits.
`vendor/` holds the downloaded sources and licenses; `upstream_patches/` records
compatibility changes. `trading_lab/upstream_setup.py` downloads the exact sources
and verifies the patched file hashes on subsequent setup.

The isolated environment is `.venv-upstream` (Python 3.10), with dependencies in
`requirements-upstream.txt`. The compact experiments retain their own runtime.

## Native execution paths

- FinMem: native `LLMAgent.step`, `BrainDB`, FAISS retrieval, importance sampling,
  decay, promotion and reflection prompts. The old Guardrails serializer is ported
  to JSON Schema/Pydantic validation with at most one model-generated schema
  correction, matching the native reask count. Exhausted validation invokes the
  authors' own HOLD policy and is explicitly labelled as a validation fallback,
  with both raw model attempts retained. The transport and
  embedding backend are replaced; the profile is neutral and stock-specific.
- FinAgent: unchanged `tools/main.py:run_step` function loaded from its source
  AST, native five prompt classes/templates, `MemoryInterface`, `DiverseQuery`
  and default technical strategies. CLI imports and its separate simulator are
  excluded. Missing trained strategy metrics, guidance, social data and article
  text are explicitly unavailable. No trading-history image is supplied.
  Its second-resolution memory IDs are patched to deterministic content hashes
  to avoid collisions during fast/cache-replayed steps.
- TradingAgents: native `GraphSetup`, analyst/debate/manager/trader/risk nodes,
  `Propagator`, `SignalProcessor`, `Reflector` and Chroma retrieval. The LangChain
  model adapter uses the budgeted transport. Native tool interfaces read only
  the current frozen observation; unavailable sources cannot access the network.
  Outcome reflections occur only after the preceding valuation is observable.

All categorical actions use a common evaluation mapping: BUY targets 100% of
the individual stock account, SELL targets 0%, and HOLD preserves the holdings.
This changes FinMem's native unit-position sizing. Accounts remain long-only,
whole-share, with the same fees, slippage and next-open execution. SELL while
already in cash produces no fill; it is still recorded as a SELL signal.

Memory starts cold; there is no paper-equivalent training phase. FinMem receives
an observed-price-only warmup using the same pre-cutoff bars. TradingAgents has
a two-round tool limit per analyst, followed by a report using returned evidence. Models are
DeepSeek V4 Flash, Qwen3 VL 8B and Qwen3 Embedding 8B via OpenRouter. The OpenAI embedding provider returned a Terms
of Service HTTP 403; those failed attempts and reservations are preserved. Qwen
embeddings passed a 4096-dimensional connectivity check.
These are modified upstream experiments, not exact paper reproductions.

## Dataset, spending and checkpoints

`experiment_september_upstream.json` uses a new run ID and reads the exact
`runs/september_21_25_qwen3/dataset.json` snapshot. Old results are preserved.
Every native completion and embedding uses the shared `runs/budget.json` cap,
request reservations, cache and raw logs. Uncertain billing is never silently
retried. Only explicit HTTP 429 rejections use the existing bounded retry slots.

Commands for replaying the completed, cached run and rebuilding the viewer:

```powershell
.venv-upstream/Scripts/python.exe -m trading_lab.runner pilot --config experiment_september_upstream.json
.venv-upstream/Scripts/python.exe -m trading_lab.runner run --config experiment_september_upstream.json
python site/build.py
python site/check_site.py
```

The full run replays cached pilot calls. The exporter adds the new run only when
all 45 decisions have completed. The website distinguishes upstream and compact
runs, links pinned source commits, displays native logs/state and supports local
`index.html` and the existing Vercel static output. No deployment was performed.

## Verification so far

All 32 unit tests passed in the isolated runtime. Website syntax and export
passed: 135 real records, 1,410 stages and 45 historical input charts.
Native imports and the paid pilot subsequently passed. The AAPL pilot decisions
were FinMem BUY, FinAgent BUY and TradingAgents HOLD. The full rerun and independent
post-run accounting audit subsequently passed. Browser checks passed for file
and HTTP loading, all three runs, every stock/date, raw logs, run switching,
mobile tabs and horizontal overflow.


## Verified September results

| Framework | Final equity | Return | Filled orders | BUY / SELL / HOLD |
| --- | ---: | ---: | ---: | --- |
| FinMem | $100,149.06 | +0.149063% | 3 | 13 / 0 / 2 |
| FinAgent | $100,070.32 | +0.070322% | 8 | 5 / 3 / 7 |
| TradingAgents | $100,000.00 | 0.000000% | 0 | 0 / 2 / 13 |
| Buy-and-hold | $100,149.06 | +0.149063% | 3 | Fixed benchmark |

FinMem's September 23 NVDA HOLD is the native validation-failure policy after
both model outputs cited a memory from the wrong layer. It is not described as
a model-chosen HOLD. Both attempts and validation errors remain in the explorer.
TradingAgents' SELL signals produced no fills because those accounts held no shares.
Repeated BUY signals do not imply additional purchases after reaching 100% allocation.

Recorded-stage billed usage is $0.18587705. A $0.01885175 reservation remains for
one request interrupted when the old process ended. Its exact cache ID was
explicitly recovered once; the original reservation was retained and the $4 cap
was unchanged. All project attempts together committed approximately $0.4186.
The exception is operational recovery, not an automatic retry of unknown billing.
The new --resume-interrupted CACHE_ID option is narrow, requires a stale named
reservation, keeps the original exposure, and blocks another unresolved recovery.

Source and patch fingerprints (including earlier integration checkpoints) are
recorded in the run's provenance.json and included in the exported dataset.
No Vercel deployment or Git push was performed; site/dist is the static bundle.
