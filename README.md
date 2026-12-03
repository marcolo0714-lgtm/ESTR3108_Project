> The September experiment using the pinned authors' source workflows is complete
> (45 decision records). The website defaults to this run and retains the two
> earlier compact runs.
> See [UPSTREAM_INTEGRATION.md](UPSTREAM_INTEGRATION.md) for the saved work and verification status.

# Historical Trading Lab

Run historical virtual-money experiments with a separate static results website. Your existing `.env` is supported and has not been modified.

## Completed upstream September run

`experiment_september_upstream.json` runs the authors' pinned workflows through
our data, model, validation and execution adapters. All 45 records are complete.
FinMem returned +0.149063% (3 filled orders), FinAgent +0.070322% (8), and
TradingAgents 0% (0). Buy-and-hold returned +0.149063%. One FinMem HOLD is the
explicitly labelled native schema-validation fallback, with both attempts saved.

Use the isolated Python 3.10 runtime for the upstream backend:

```powershell
.venv-upstream/Scripts/python.exe -m trading_lab.runner run --config experiment_september_upstream.json
python site/audit_experiment.py experiment_september_upstream.json
python site/build.py
```

Replaying uses cached calls. Source pins, patches, dependency locks, limitations,
and recovery details are recorded in `UPSTREAM_INTEGRATION.md` and the run's
`provenance.json`. The website defaults to this upstream run.

## Earlier compact runs

**November status:** the Qwen3 vision run is complete: 45 decisions, 285 model stages,
including 15 image calls. Results are in
`runs/three_stocks_five_days_qwen3/results.json`. Every framework chose HOLD
for every decision and remained in cash (0% return); buy-and-hold returned
-0.0738447%. Billed API usage is $0.0661191, with a separate $0.03378325
reservation retained from the earlier failed Gemini request. The results website
is built for local viewing and traditional static hosting; the original Gemini attempt remains preserved separately.

The completed run uses DeepSeek V4 Flash for text and Qwen3 VL 8B Instruct for
chart descriptions. Model outputs are preserved in the shared API cache.
Verified news-ID prefixes and technical references are mapped to canonical
references with the original mappings recorded; ungrounded references stop
the run. Temporary Windows checkpoint file locks are retried.

**Framework fidelity:** these are compact, paper-inspired educational adaptations,
not the original repositories. See [SOURCES.md](SOURCES.md) for preserved mechanisms,
departures, original repositories and paper links. These historical compact
results remain separate from the completed upstream experiment above.

## Run the compact backend on this machine

From PowerShell in this folder:

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m trading_lab.runner check
python -m trading_lab.runner prepare
python -m trading_lab.runner pilot
python -m trading_lab.runner run
```

Or, after installing requirements:

```powershell
.\run_experiment.ps1
```

`check` performs DNS, key and model-catalog checks without paid generation.
An optional `--config` selects a separate experiment without changing the
default November run. The complete September 21–25 experiment is recorded under
`runs/september_21_25_qwen3/`, with final valuation on September 28.
FinMem returned +0.030314%, FinAgent +0.156912%, TradingAgents 0%, and
buy-and-hold +0.149063%. FinMem executed two buys; FinAgent executed one buy.
September billed model usage, including its pilot, totals $0.068097899344;
one failed HTTP 429 request retains a separate $0.03378325 reservation.
Resume/reproduce with
`python -m trading_lab.runner run --config experiment_september.json`.
For the first-stock, first-day pilot only, use
`python -m trading_lab.runner pilot --config experiment_september.json`.

`prepare` also downloads and caches historical data. `pilot` runs the first stock
and day for all three adaptations. `run` executes that pilot first, then the full
comparison. The full run reuses pilot API responses, so they are not billed twice.

Only `pilot` and `run` make paid model requests. Keep one process at a time. An
exclusive lock prevents concurrent runners. A stale lock must be checked against
running processes before removing it. Interrupted runs reuse saved API responses
and reconstruct memory/portfolios; they do not begin again with paid fresh calls.

## Experiment settings

Edit `experiment.json` before the first run:

- Stocks: AAPL, MSFT, NVDA.
- Five decision sessions: 16–20 November 2026. Last execution and valuation:
  next available trading session after the final decision (normally 23 November).
- Independent stock accounts per framework, initially $33,333.33 each. Aggregate
  starting equity is $100,000 per framework. No cash transfers across stocks.
- Daily decisions use information through 16:00 America/New_York. Next-session
  opening prices determine fills; valuation is at that session's close.
- Whole shares, long-only, no borrowing; 5 basis points commission and 5 basis
  points slippage per side. HOLD leaves the account unchanged.
- Buy-and-hold uses the same opening session and transaction costs.
- 100 calendar days of price history and up to seven days of news context.
- Massive headlines only (Yahoo Finance still supplies prices). No invented article text, news, fundamentals or social
  posts. Missing/insufficient news or prices stops the run.
- Cash dividends accrue on the ex-dividend date to shares held before that
  session's opening trades, as a nonspendable receivable included in equity.
  Payment dates and taxes are not modeled. Stock splits still stop preparation.
  Initial version supports regular full trading sessions.

Massive is selected: set `MASSIVE_API_KEY` in `.env`. Historical ticker news is
downloaded with pagination, cached without credentials or sentiment scores, and
requests are spaced thirteen seconds apart. All frameworks share the frozen
headline dataset. Publication timestamps do not verify historical availability.

GDELT requires no news API key. Alpha Vantage is optional:
set `ALPHAVANTAGE_API_KEY` in `.env` only when selecting that provider.
The NEWS_SENTIMENT endpoint requires account access (currently documented as
premium); the runner reports entitlement/quota errors without generating news.
No subscription is purchased automatically. It requests one bounded historical
window per stock, caches headlines and publication timestamps, and excludes the
provider's sentiment scores and summaries from model inputs. Provider publication
time is not independently verified historical availability time.

`news_provider` in `experiment.json` supports `massive` (selected), `alpha_vantage`, `gdelt`,
or `auto` (GDELT first, then Alpha Vantage on failure). Requests retry temporary
HTTP/network/non-JSON errors up to three times; diagnostics omit credentials.
HTTP 429 responses wait 30 then 60 seconds before retries (honoring numeric
Retry-After values up to 60 seconds). GDELT downloads are spaced six seconds
apart. Persistent 429 responses still stop the run; retry later after cooldown.

When using GDELT later than its rolling window, choose a recent completed week
or use an already cached dataset. Change `run_id` when changing a completed
experiment's configuration. The spending ledger remains shared across run IDs.

## Budget

The experiment cap is $4, leaving $1 of your $5 budget as headroom. All paid calls
use explicit provider price ceilings: $0.25 per million input tokens and $1 per
million output tokens. Model substitutions are disabled. The catalog and key
allowance are checked before generation; selected model metadata is recorded.

`runs/budget.json` records pre-request reservations and returned billed usage.
Unknown costs/timeouts retain reservations. Such requests are not automatically
reissued. Invalid model outputs are saved for diagnosis and stop the experiment;
they are never silently converted to HOLD decisions.

Explicit HTTP 429 rejections may be retried on resume after a cooldown, with
at most three attempts per request. Every failed attempt's reservation remains
in the ledger; each retry receives a separate reservation under the same cap.
Timeouts, other HTTP errors, and invalid responses remain blocked from retries.
Do not delete the ledger or
unresolved reservations to resume: first reconcile them against OpenRouter usage.
An additional per-key OpenRouter spending cap is recommended for independent
enforcement. Top-up fees, unrelated uses of the same key, or other applications
are outside the local experiment ledger.

## Files and results

```text
experiment.json                  Experiment settings (no credentials)
trading_lab/                     Data, agents, OpenRouter, accounting, runner
tests/                           Offline correctness checks, no paid calls
data/raw/                        Cached real service responses
data/prepared/                   Frozen dataset and provenance hash
runs/preflight.json              Connectivity and read-only API checks
runs/budget.json                 Shared paid-call ledger
runs/api_cache/                  Prompts, explanations, model IDs, usage
runs/three_stocks_five_days_qwen3/
  config.json                    Frozen configuration
  dataset.json                   Frozen source dataset
  status.json                    Explicit running/blocked/complete state
  pilot.json                     Pilot status, if successful
  charts/                        Charts containing only pre-decision prices
  decisions/                     Inputs, behaviours, model logs and fills
  results.json                   Written only after all 45 decisions complete
```

Raw prompts and outputs are recorded, not a claim to access private model
reasoning. Credentials are read into memory and never put into prompts, logs,
web assets, archives, or source control. Failed calls do not dump authentication
headers or request bodies.

## Website stage

The website is a standalone static bundle, with no ChatGPT hosting dependency.
Open `site/index.html` or `site/dist/index.html` directly to view the results.
The bundled data script supports local `file://` loading without JSON fetches.

`site/` contains the source and `site/dist/` the deployable static viewer. It has
the upstream September run and the compact September/November runs, with
upstream selected by default. Across the three runs it includes 135 records,
1,410 workflow stages and 45 historical charts, with separate equity curves,
BUY/SELL/HOLD labels, explicit validation fallbacks and run-specific API costs. It also has results
tables, a stock/date decision explorer, source headlines, raw recorded requests
and responses, evidence links, memory/reflection/debate displays, and account
details. Mobile uses framework tabs; desktop uses three columns.
The site reads saved files and needs no API key or paid calls to view.

For Vercel, import `site` as the Root Directory, choose Other as the framework,
leave Build/Install Commands empty, and use `dist` as Output Directory.
`site/vercel.json` supplies these static settings. No environment variables are
required. See `site/README.md` for deployment, rebuilding, and browser checks.
No new experiment run is needed.

## Interpretation

Five days is a behaviour demonstration, not evidence of investment skill. LLM
pretraining may contain subsequent outcomes. Headline first-seen timestamps are
not verified publication times, and headlines may be revised. Current accounting
fundamentals and unrestricted web search are deliberately absent. Inspect data
display/reuse terms before publicly publishing downloaded content.
