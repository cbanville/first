"""Tool registry: JSON schemas the agent sees, and the local functions that run them.

These are Managed Agents *custom tools*: Claude decides to call one, the session pauses, this
process runs the function on your machine and sends the result back. Data API keys (EIA) stay
on your machine and never enter the agent's sandbox or transcript.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any, Callable

from .. import config
from . import journal, macro, market_data, positioning

INSTRUMENT_KEYS = list(config.INSTRUMENTS)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict
    fn: Callable[..., Any]
    needs_session: bool = False

    def spec(self) -> dict:
        return {"type": "custom", "name": self.name, "description": self.description,
                "input_schema": self.input_schema}


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


_INSTRUMENT = {"type": "string", "description": f"One of {INSTRUMENT_KEYS}. Aliases like 'oil' or 'xau' work."}

_SCENARIO = _obj({
    "name": {"type": "string", "enum": ["bull", "base", "bear"]},
    "probability": {"type": "number", "minimum": 0, "maximum": 1},
    "price_low": {"type": "number"},
    "price_high": {"type": "number"},
    "trigger": {"type": "string", "description": "What would have to happen for this scenario."},
}, ["name", "probability", "price_low", "price_high", "trigger"])

_LEG = _obj({
    "kind": {"type": "string", "enum": ["call", "put", "underlying"]},
    "side": {"type": "string", "enum": ["long", "short"]},
    "quantity": {"type": "number", "description": "Number of contracts/units (default 1)."},
    "strike": {"type": "number", "description": "Required for options."},
    "days_to_expiry": {"type": "number", "description": "Calendar days; defaults to the strategy's."},
    "premium": {"type": "number", "description": "Observed price per unit; theoretical if omitted."},
    "iv": {"type": "number", "description": "Per-leg implied vol (decimal) to model skew."},
}, ["kind", "side"])


TOOLS: list[Tool] = [
    Tool(
        "get_market_snapshot",
        "Current price, 1d-1y returns, 52-week range, moving averages and trend regime, RSI, MACD, "
        "Bollinger, ATR, realized vol (20d/60d/1y), swing support/resistance, CTA-style systematic "
        "signals, the CBOE implied-vol index (OVX for crude, GVZ for gold) vs realized vol, and 60-day "
        "correlations with the dollar, 10y yield and S&P 500. Start every analysis here. Also accepts "
        "context symbols: dxy, us10y, spx, vix, or any Yahoo Finance symbol.",
        _obj({"instrument": _INSTRUMENT}, ["instrument"]),
        market_data.get_market_snapshot,
    ),
    Tool(
        "get_price_history",
        "OHLCV bars for charting-style reasoning about structure, ranges and breakouts. Long series "
        "are down-sampled to <=130 rows.",
        _obj({
            "instrument": _INSTRUMENT,
            "period": {"type": "string", "enum": ["5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y"]},
            "interval": {"type": "string", "enum": ["1h", "1d", "1wk", "1mo"]},
        }, ["instrument"]),
        market_data.get_price_history,
    ),
    Tool(
        "get_futures_curve",
        "Futures term structure from individual contract months: contango vs backwardation, M1-M2 "
        "spread, and annualized roll yield for a long position. Essential for crude (tightness "
        "signal and carry); for gold it mostly reflects financing cost.",
        _obj({"instrument": _INSTRUMENT,
              "contracts": {"type": "integer", "minimum": 2, "maximum": 18}}, ["instrument"]),
        market_data.get_futures_curve,
    ),
    Tool(
        "get_options_snapshot",
        "Options-market read from the liquid ETF proxy (USO for WTI, BNO for Brent, GLD for gold, SLV, "
        "UNG): ATM implied-vol term structure, 1-sd expected move per expiry, 25-delta risk reversal "
        "(skew) and butterfly, put/call volume and open-interest ratios. Use it to judge whether "
        "options are cheap or rich and which way the market is hedging.",
        _obj({"instrument": _INSTRUMENT,
              "max_expiries": {"type": "integer", "minimum": 1, "maximum": 10}}, ["instrument"]),
        market_data.get_options_snapshot,
    ),
    Tool(
        "compute_price_distribution",
        "Quantitative baseline forecast: price percentiles (p5..p95) and probability of finishing "
        "above given levels at each horizon, under (a) the options market's implied vol, (b) 60d "
        "realized vol and (c) the empirical distribution of ~10 years of N-day returns. Your scenarios "
        "must be compared against this. Pass an instrument, or an explicit spot and vol.",
        _obj({
            "instrument": _INSTRUMENT,
            "spot": {"type": "number"},
            "vol": {"type": "number", "description": "Annualized vol as a decimal, e.g. 0.32."},
            "horizons_days": {"type": "array", "items": {"type": "integer", "minimum": 1, "maximum": 504},
                              "description": "Trading-day horizons, e.g. [5, 21, 63]."},
            "levels": {"type": "array", "items": {"type": "number"},
                       "description": "Price levels to get P(price above level at horizon)."},
        }),
        market_data.compute_price_distribution,
    ),
    Tool(
        "get_cot_positioning",
        "CFTC Commitments of Traders (disaggregated): managed-money long/short/net, net as % of open "
        "interest, 1w/4w changes, 3-year percentile and z-score, plus producer/merchant and swap "
        "dealer nets. Use for crowding and squeeze/liquidation risk.",
        _obj({"instrument": _INSTRUMENT}, ["instrument"]),
        positioning.get_cot_positioning,
    ),
    Tool(
        "get_macro_indicators",
        "FRED macro dashboard: 10y real yield (DFII10), 10y and 2y nominal yields, 10y breakeven "
        "inflation, Fed funds, broad USD index, with 1w/1m/3m/1y changes and 1y percentile. Pass "
        "series_ids to fetch any other FRED series (e.g. DCOILBRENTEU, T5YIFR, BAMLH0A0HYM2).",
        _obj({"series_ids": {"type": "array", "items": {"type": "string"}}}),
        macro.get_macro_indicators,
    ),
    Tool(
        "get_eia_petroleum_status",
        "Latest EIA Weekly Petroleum Status: US commercial crude, Cushing, gasoline, distillate and "
        "SPR stocks, field production and refinery utilization, each with week-over-week change and "
        "deviation from the 5-year average for the same week. Crude oil analysis only.",
        _obj({}),
        macro.get_eia_petroleum_status,
    ),
    Tool(
        "analyze_option_strategy",
        "Exact numbers for any futures/options structure: net debit/credit, max profit, max loss "
        "(or 'unlimited'), breakevens, aggregate Greeks, probability of profit and expected P&L under "
        "the market-implied distribution, a payoff table, and - if you pass `view` - expected P&L "
        "under YOUR forecast distribution (the edge). Use model='black76' with the futures price for "
        "options on futures (CL multiplier 1000, GC 100), or model='bs' with the ETF price for ETF "
        "options (multiplier 100). Never compute option numbers by hand; always use this tool.",
        _obj({
            "underlying_price": {"type": "number"},
            "legs": {"type": "array", "items": _LEG, "minItems": 1},
            "implied_vol": {"type": "number", "description": "Annualized implied vol, decimal (e.g. 0.30)."},
            "days_to_expiry": {"type": "number", "description": "Calendar days to (first) expiry."},
            "risk_free_rate": {"type": "number"},
            "model": {"type": "string", "enum": ["black76", "bs"]},
            "contract_multiplier": {"type": "number"},
            "view": _obj({"expected_price": {"type": "number"},
                          "vol": {"type": "number"}}, ["expected_price"]),
        }, ["underlying_price", "legs", "implied_vol", "days_to_expiry"]),
        market_data.analyze_option_strategy,
    ),
    Tool(
        "record_forecast",
        "Record your final forecast in the forecast journal so it can be scored later. Call once per "
        "instrument after your analysis is complete (calling again in the same session replaces the "
        "entry). Returns a forecast_id - cite it at the end of the report.",
        _obj({
            "instrument": _INSTRUMENT,
            "horizon_days": {"type": "integer", "minimum": 1, "description": "Calendar days."},
            "spot_at_forecast": {"type": "number"},
            "bias": {"type": "string", "enum": ["bullish", "bearish", "neutral"]},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1,
                           "description": "Probability you assign to the bias being right."},
            "scenarios": {"type": "array", "items": _SCENARIO, "minItems": 3, "maxItems": 3},
            "invalidation_price": {"type": "number"},
            "key_levels": _obj({"support": {"type": "array", "items": {"type": "number"}},
                                "resistance": {"type": "array", "items": {"type": "number"}}}),
            "key_drivers": {"type": "array", "items": {"type": "string"}},
            "catalysts": {"type": "array", "items": _obj({"date": {"type": "string"},
                                                          "event": {"type": "string"}}, ["date", "event"])},
            "trade_idea": _obj({
                "vehicle": {"type": "string", "enum": ["futures", "futures_options", "etf_options", "none"]},
                "structure": {"type": "string"},
                "legs": {"type": "array", "items": _LEG},
                "max_loss": {"type": "string"},
                "max_gain": {"type": "string"},
                "breakevens": {"type": "array", "items": {"type": "number"}},
                "risk_pct_of_capital": {"type": "number"},
                "exit_rules": {"type": "string"},
            }, ["vehicle", "structure"]),
            "summary": {"type": "string"},
        }, ["instrument", "horizon_days", "spot_at_forecast", "bias", "confidence", "scenarios",
            "invalidation_price", "summary"]),
        lambda session_id=None, **kw: journal.record_forecast(kw, session_id=session_id),
        needs_session=True,
    ),
    Tool(
        "get_forecast_track_record",
        "Your own past forecasts scored against realized prices: direction hit rate, scenario-range "
        "hit rates, Brier score and confidence calibration, plus open forecasts marked to market. "
        "Check it before forecasting to calibrate your confidence.",
        _obj({"instrument": _INSTRUMENT}),
        journal.get_forecast_track_record,
    ),
]

BY_NAME = {t.name: t for t in TOOLS}


def _json_default(o: Any):
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    if hasattr(o, "isoformat"):
        return o.isoformat()
    if hasattr(o, "item"):
        return o.item()
    return str(o)


def _clean(o: Any) -> Any:
    if isinstance(o, float):
        return None if math.isnan(o) or math.isinf(o) else o
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def run_tool(name: str, tool_input: dict | None, session_id: str | None = None) -> tuple[str, bool]:
    """Execute a tool. Returns (text_result, is_error)."""
    tool = BY_NAME.get(name)
    if tool is None:
        return f"Unknown tool {name!r}. Available: {sorted(BY_NAME)}", True
    args = dict(tool_input or {})
    allowed = set(tool.input_schema["properties"])
    unknown = set(args) - allowed
    if unknown:
        return f"Unexpected argument(s) {sorted(unknown)} for {name}; allowed: {sorted(allowed)}", True
    missing = [k for k in tool.input_schema.get("required", []) if k not in args]
    if missing:
        return f"Missing required argument(s) {missing} for {name}", True
    if tool.needs_session:
        args["session_id"] = session_id
    try:
        result = tool.fn(**args)
    except Exception as exc:  # noqa: BLE001 - report every failure back to the agent
        return f"{name} failed: {type(exc).__name__}: {exc}", True
    return json.dumps(_clean(result), default=_json_default, separators=(",", ":")), False
