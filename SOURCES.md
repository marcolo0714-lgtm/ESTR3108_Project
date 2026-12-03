# Implementation provenance

The earlier September and November runs use independent, compact educational
adaptations of FinMem, FinAgent and TradingAgents. They must not be presented as
published-performance reproductions or benchmarks of the authors' original code.

A separate upstream integration downloads pinned authors' sources
and calls their native workflows through adapters. Native imports and a three-decision pilot succeeded after authorization.
The full upstream September run is complete: 45 records, with one explicitly
labelled native validation fallback. It is included in the local website bundle.
See UPSTREAM_INTEGRATION.md, upstream_sources.json and upstream_patches/ for the
execution paths, exact source versions and adaptations.

Original repositories (pinned sources downloaded for the upstream integration):

- FinMem: https://github.com/pipiku915/FinMem-LLM-StockTrading
- FinAgent: https://github.com/DVampire/FinAgent
- TradingAgents: https://github.com/TauricResearch/TradingAgents

Architectural references:

- FinMem: https://arxiv.org/abs/2311.13743
- FinAgent: https://arxiv.org/abs/2402.18485
- TradingAgents: https://arxiv.org/abs/2412.20138

Compact runs: explicit departures from the original experiments:

| Framework | Preserved architectural idea | Compact adaptation |
| --- | --- | --- |
| FinMem | Profile, layered memory, retrieval, working memory, decision | Three layers; fixed decay constants; lexical cosine replaces learned embeddings; simplified importance and access-based promotion; headline inputs replace filings and full articles; no paper-equivalent training phase |
| FinAgent | Market intelligence, visual input, two reflection levels, technical tools, decision | Qwen3 VL 8B Instruct describes the chart; DeepSeek uses that description; bounded recent-context retrieval replaces diversified embedding retrieval; prior observed fills support high-level reflection; no RL expert policies |
| TradingAgents | Specialist analysts, bull/bear exchange, research manager, trader, risk committee, portfolio manager | One sequential round per committee; no fabricated fundamentals/social data; each missing source is declared; no original LangGraph runtime |

These differences affect outputs. The compact-run UI uses "educational adaptations"
and explains them. Modified upstream runs use a separate label and source provenance. No framework ranking generalizes beyond the selected short run.

Data/service documentation:

- Yahoo research client and use restrictions: https://github.com/ranaroussi/yfinance
- Massive ticker news (selected): https://massive.com/docs/rest/stocks/news
- GDELT rolling recent-news search: https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/
- Alpha Vantage NEWS_SENTIMENT (optional news provider): https://www.alphavantage.co/documentation/#news-sentiment
- OpenRouter provider price ceilings: https://openrouter.ai/docs/guides/routing/provider-selection
- OpenRouter key allowance: https://openrouter.ai/docs/api/reference/limits

GDELT outputs here contain titles, URLs, domains and first-seen timestamps, not
verified full text/publication timestamps. Headline revisions are a residual
historical leakage risk. Source URLs and raw responses are preserved. A daily
query is capped at 250 results; recent inputs are capped at eight headlines.

Alpha Vantage inputs use headlines and provider-reported UTC publication times;
these are not independently verified historical availability times. Provider
sentiment scores and summaries are excluded. The bounded query is capped at 1000
articles and stops on saturation rather than accepting silently truncated data.
