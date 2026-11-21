# Commodity Strategist Agent: Oil & Gold

An AI research agent that covers **crude oil (WTI, Brent)** and **gold** (plus silver, natural gas and
copper). It pulls live market data, reads the latest news, builds a probabilistic forecast
(bull/base/bear scenarios with odds), and turns the view into a concrete **futures or options trade
with defined risk**. It can also conclude that there is no trade.

Every forecast is written to a journal and later **scored against what actually happened**. Unless
you measure it, you cannot tell whether a forecasting agent has any skill.

> Research tool only. It never places orders. Nothing it produces is investment advice. Futures and
> options can lose more than you expect.

## How it works

```
 your machine                                   Anthropic (Claude Managed Agents)
 ─────────────────────────────                  ──────────────────────────────────────
 python -m commodity_agent analyze gold  ─────▶ session (Claude Opus 5.5, effort: high)
                                                 │  web_search / web_fetch  → news, OPEC, Fed, EIA
   data tools run HERE  ◀── custom tool call ────┤  bash / read / write     → sandbox calculations
   (Yahoo, FRED, CFTC, EIA,  ── result ─────────▶│
    options math, journal)                       │  writes /mnt/session/outputs/report.md
                                                 │  grader checks report vs rubric → revise
 reports/<date>_gold/report.md  ◀── download ────┘
```

- **Claude Managed Agents** runs the agent loop and a sandbox container on Anthropic's side. The
  agent is created once and reused for every run (`setup`). It is a beta product: you pay for session
  runtime (about $0.08/hour) on top of tokens, and session history is kept until you delete it.
- **Custom tools** run on your machine, so data API keys never enter the agent's sandbox or transcript.
- **Outcome grading**: a full analysis starts as an *outcome* with a 12-point rubric
  (`commodity_agent/prompts.py`). A separate grader checks the report and the agent revises it
  until it passes, up to `--max-iterations` rounds.
- **Spend cap**: every session has a hard dollar budget (default $10, `--budget`).

## The agent's toolkit

| Tool | What it gives the agent | Source |
|---|---|---|
| `get_market_snapshot` | Price, returns, 52w range, moving averages and trend regime, RSI, MACD, ATR, Bollinger, realized vol, swing levels, CTA-style signals, OVX/GVZ implied vol vs realized, correlations to USD/yields/S&P | Yahoo Finance |
| `get_price_history` | OHLCV bars (down-sampled) | Yahoo Finance |
| `get_futures_curve` | Contango or backwardation, M1-M2 spread, roll yield, most-active contract | Yahoo Finance (contract months) |
| `get_options_snapshot` | ATM IV term structure, expected moves, 25-delta skew and fly, put/call ratios; IVs re-solved from bid/ask mids | ETF option chains (USO, BNO, GLD, SLV, UNG) |
| `compute_price_distribution` | Price percentiles and P(above level) at each horizon, implied vs realized vs 10-year empirical. This is the market's baseline forecast. | computed |
| `get_cot_positioning` | Managed-money net, % of OI, weekly change, 3-year percentile and z-score | CFTC (public API) |
| `get_macro_indicators` | Real yields, nominal yields, breakevens, Fed funds, broad USD, or any FRED series | FRED (no key) |
| `get_eia_petroleum_status` | US crude, Cushing, gasoline and distillate stocks vs 5-year average; production; refinery runs | EIA (free key) |
| `analyze_option_strategy` | Black-76 / Black-Scholes pricing of any multi-leg structure: debit/credit, max P&L, breakevens, Greeks, probability of profit, expected P&L under the market's view and under the agent's own | computed |
| `record_forecast` / `get_forecast_track_record` | Forecast journal, hit rates, Brier score, confidence calibration | local `journal/forecasts.jsonl` |
| `web_search`, `web_fetch` (built in) | News and official releases, limited by default to ~30 reputable financial and energy sites | Anthropic |

The system prompt (`commodity_agent/prompts.py`) sets out the oil and gold framework: OPEC+, shale,
sanctions, inventories, curve, cracks, positioning, the dollar; and for gold, real yields, the Fed,
central-bank buying, ETF flows and haven demand. It also sets the rules: every number must come from
a tool or a dated source, the implied-vol distribution is the baseline to beat, probabilities must
be calibrated, option math only comes from the calculator, and risk per idea is 1-2% of capital.

## Setup

```bash
cd commodity-agent
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # add ANTHROPIC_API_KEY (and optionally EIA_API_KEY)

python -m commodity_agent setup
```

`setup` creates the environment and agent once and saves their IDs to `.agent_state.json`. Re-run it
after editing the prompt, tools or news-site list; it updates the same agent to a new version.

**Network for the agent's sandbox.** By default the agent's web tools (and sandbox) can reach only
the news and data sites in `config.NEWS_DOMAINS`. `setup --unrestricted` gives the sandbox and web
tools full internet access instead. That widens research, but also everything the sandbox can reach,
so only use it if the curated list is too narrow.

## Usage

```bash
# Full report: forecast, scenarios, trade idea; graded against the rubric
python -m commodity_agent analyze gold --horizon 30
python -m commodity_agent analyze wti brent --horizon 14 --question "Is the backwardation sustainable into OPEC+?"

# Stay in the session afterwards to ask follow-ups ("what if CPI is hot?", "show me a cheaper structure")
python -m commodity_agent analyze gold --chat

# Cheaper and faster: one pass, no grader loop
python -m commodity_agent analyze wti --no-outcome --budget 4

# Open-ended Q&A with the strategist
python -m commodity_agent chat

# How have past forecasts done? (direction hit rate, range hit rate, Brier score, calibration)
python -m commodity_agent score

# Run any data tool yourself, with no Claude call and no cost
python -m commodity_agent tool                                    # list tools
python -m commodity_agent tool get_market_snapshot '{"instrument": "gold"}'
python -m commodity_agent tool analyze_option_strategy '{"underlying_price": 84, "implied_vol": 0.5,
  "days_to_expiry": 30, "contract_multiplier": 1000,
  "legs": [{"kind": "call", "side": "long", "strike": 85}, {"kind": "call", "side": "short", "strike": 95}]}'
```

Reports are saved to `reports/<timestamp>_<instrument>/report.md`. The run prints a Console link
where you can watch the session live, with every tool call, search and grader verdict.

## Things to know about the data

- **Yahoo Finance** futures quotes are delayed about 10-15 minutes and are unofficial. They're fine
  for research, not for execution.
- **Options** come from US-listed ETF proxies (GLD for gold, USO for WTI), not from CME futures
  options, which have no free chain data. GLD vol tracks gold vol closely. USO roughly tracks WTI
  front-month vol but is distorted by its roll. For CME orders, re-price with your broker's chain:
  pass the observed premiums as `premium` on each leg in `analyze_option_strategy`.
- **COT** reports Tuesday positions, published the following Friday.
- **EIA** inventory data needs a free key (`EIA_API_KEY`). Without it the agent falls back to web search.

## Customizing

| Change | Where |
|---|---|
| Strategy framework, rules, tone | `SYSTEM_PROMPT` in `commodity_agent/prompts.py`, then re-run `setup` |
| What a "good report" means | `REPORT_RUBRIC` in the same file (no setup needed) |
| Instruments, contract specs, COT codes, ETF proxies | `INSTRUMENTS` in `commodity_agent/config.py` |
| Allowed news sites | `NEWS_DOMAINS` in `config.py`, then re-run `setup` |
| Model / effort / budget | `.env` (`COMMODITY_AGENT_MODEL`, `COMMODITY_AGENT_EFFORT`, `COMMODITY_AGENT_BUDGET_USD`), then `setup` |
| New data source | add a function and a `Tool(...)` entry in `commodity_agent/tools/__init__.py`, then `setup` |

## Tests

```bash
pytest -q
```

The suite runs offline. It covers option pricing (parity, known values, Greeks vs finite
differences, IV round-trips), strategy payoffs (spreads, naked shorts, calendars), indicators,
forecast validation and scoring, the agent definition, and the session loop: custom tool
round-trips, unattended permission denial, and recovery from a dropped stream.

## Ideas for next steps

- Run it on a schedule (e.g. a weekday-morning brief) with Managed Agents scheduled deployments.
  The data tools would then need to run in the sandbox or behind an MCP server, since no local
  process would be listening.
- Paper-trade the recorded trade ideas and track P&L, not just forecast accuracy.
- Add CME futures-options chains from a broker API, crack spreads (RB/HO vs CL), and the
  Brent-WTI spread as first-class tools.
