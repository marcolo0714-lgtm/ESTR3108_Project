# Historical Trading Lab website

Static viewer for the completed September and November experiments.
The experiment selector defaults to `september_21_25_qwen3` (September 21–25),
with `three_stocks_five_days_qwen3` (November 16–20) retained for comparison.
No API keys or model calls are needed to view it. `dist/` contains the deployable
site, all three recorded datasets, and 45 historical input charts.

Results, equity curves, trade counts, dates, API costs, and decision logs follow
the selected run. September shows all three frameworks' individual equity
curves and trade signals; November groups the overlapping cash curves. The
reported API cost is specific to the selected experiment, including its pilot.
Failed-request reservations are displayed separately. HOLD leaves the existing
shares unchanged, regardless of the model's unused target-allocation field.

To view locally, double-click either `site/index.html` or
`site/dist/index.html`. Keep the accompanying `data/` and `charts/` directories.
The data is loaded by a bundled classic script; no HTTP server, fetch request,
ChatGPT sign-in, or external hosting is required.

An HTTP preview is also supported. From this directory:

```powershell
python -m http.server 8765 --directory dist
```

Open http://localhost:8765 in your browser.

## Vercel deployment

Import the repository into Vercel with these settings:

| Setting | Value |
| --- | --- |
| Root Directory | `site` if importing the whole project; repository root if importing only this website |
| Framework Preset | Other |
| Build Command | Empty / disabled |
| Install Command | Empty / disabled |
| Output Directory | `dist` |
| Environment variables | None |

`vercel.json` supplies the static settings. Commit the generated `dist/` directory
with the website before deploying. No Python or Node installation/build step is
needed on Vercel; the export is already built. Hash-based navigation also works
on ordinary static hosts without route rewrites. Do not upload the experiment's
parent folder or its `.env`.

The previous ChatGPT hosting manifest has been removed. This version is prepared
for Vercel or another static host; it has not been deployed to Vercel yet.

To rebuild the export from the parent experiment project:

```powershell
python build.py
node --check app.js
```

The exporter requires a complete real run, allowlists exported fields, and
checks the payload against configured credentials before writing it. The
deployment is rooted at this directory; the parent's `.env` is excluded.

Optional browser checks use Python Playwright and an installed Chrome browser:

```powershell
python check_site.py
```

The viewer includes aggregate/per-stock equity comparisons, all 135 decision records,
1,410 recorded workflow stages, evidence links, raw request/response records, memory
and reflection displays, and the experiment's assumptions and limitations.
Small screens use one framework tab at a time; desktop shows three columns.
Run-aware URLs retain the chosen experiment, stock and date. Existing date-only
November bookmarks also work. `data/experiments.json` contains all three datasets;
the download link in Experiment details exports the selected run only.

## Modified upstream runs

The exporter can add a completed upstream run from `experiment_september_upstream.json`.
It excludes blocked or incomplete runs. Upstream and compact runs have distinct
labels; details show source commits, adaptations and the categorical sizing rule.
The upstream rerun is complete. The bundle contains 135 records across the new
upstream run and the two existing compact runs, with upstream selected by default.
One FinMem HOLD is explicitly labelled as the authors' native validation fallback.
