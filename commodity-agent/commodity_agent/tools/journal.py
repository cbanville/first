"""Forecast journal: every forecast the agent makes is recorded, then scored against what
actually happened. This is how you find out whether the agent has any skill."""

from __future__ import annotations

import json
import math
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from .. import config

SCENARIO_NAMES = ("bull", "base", "bear")


def _path() -> Path:
    p = config.JOURNAL_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def load_forecasts() -> list[dict]:
    p = _path()
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def _write_all(rows: list[dict]) -> None:
    p = _path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r) + "\n" for r in rows))
    tmp.replace(p)


def _validate(f: dict) -> None:
    inst = config.resolve_instrument(f["instrument"])
    if not inst:
        raise ValueError(f"unknown instrument {f['instrument']!r}; use one of {list(config.INSTRUMENTS)}")
    scen = f["scenarios"]
    names = sorted(s["name"] for s in scen)
    if names != sorted(SCENARIO_NAMES):
        raise ValueError("scenarios must be exactly bull, base and bear")
    total = sum(float(s["probability"]) for s in scen)
    if abs(total - 1.0) > 0.011:
        raise ValueError(f"scenario probabilities must sum to 1.0 (got {total:.3f})")
    for s in scen:
        if float(s["price_low"]) > float(s["price_high"]):
            raise ValueError(f"scenario {s['name']}: price_low > price_high")
    if not 0 <= float(f["confidence"]) <= 1:
        raise ValueError("confidence must be between 0 and 1")
    if int(f["horizon_days"]) < 1:
        raise ValueError("horizon_days must be >= 1")


def record_forecast(forecast: dict, session_id: str | None = None) -> dict:
    """Validate and persist a forecast. Re-recording the same instrument and horizon in the
    same session replaces the earlier entry (the agent may revise its report)."""
    _validate(forecast)
    inst = config.resolve_instrument(forecast["instrument"])
    now = datetime.now(timezone.utc)
    horizon = int(forecast["horizon_days"])
    rows = load_forecasts()
    existing = next((r for r in rows if session_id and r.get("session_id") == session_id
                     and r["instrument"] == inst.key and r["horizon_days"] == horizon), None)
    entry = {
        **forecast,
        "id": existing["id"] if existing else f"fc_{now:%Y%m%d}_{inst.key}_{uuid.uuid4().hex[:6]}",
        "instrument": inst.key,
        "yahoo_symbol": inst.yahoo,
        "created_at": now.isoformat(),
        "target_date": (now.date() + timedelta(days=horizon)).isoformat(),
        "session_id": session_id,
    }
    if existing:
        rows = [entry if r["id"] == existing["id"] else r for r in rows]
    else:
        rows.append(entry)
    _write_all(rows)
    return {"recorded": True, "forecast_id": entry["id"], "target_date": entry["target_date"],
            "replaced_previous": bool(existing), "journal": str(_path())}


def _close_on_or_after(symbol: str, day: date) -> tuple[float, str] | None:
    import yfinance as yf
    start = day - timedelta(days=1)
    df = yf.Ticker(symbol).history(start=start.isoformat(), end=(day + timedelta(days=10)).isoformat(),
                                   interval="1d", auto_adjust=False)
    if df is None or df.empty:
        return None
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)
    df = df[df.index >= pd.Timestamp(day)]
    if df.empty:
        return None
    return float(df["Close"].iloc[0]), df.index[0].date().isoformat()


def _latest_close(symbol: str) -> float | None:
    import yfinance as yf
    df = yf.Ticker(symbol).history(period="5d", interval="1d", auto_adjust=False)
    return None if df is None or df.empty else float(df["Close"].iloc[-1])


def score_forecast(f: dict, realized: float) -> dict:
    """Score one forecast against the realized price at its target date."""
    spot = float(f["spot_at_forecast"])
    move = realized / spot - 1
    bias = f["bias"]
    # A neutral call counts as a hit when the move stays within the band (default +/-2%).
    flat_band = float(f.get("neutral_band_pct", 0.02))
    if bias == "bullish":
        direction_hit = move > 0
    elif bias == "bearish":
        direction_hit = move < 0
    else:
        direction_hit = abs(move) <= flat_band

    scen = {s["name"]: s for s in f["scenarios"]}

    def contains(s):
        return float(s["price_low"]) <= realized <= float(s["price_high"])

    hits = [n for n, s in scen.items() if contains(s)]
    if hits:
        outcome = max(hits, key=lambda n: float(scen[n]["probability"]))
    else:  # outside every range: attribute to the nearest one
        outcome = min(scen, key=lambda n: min(abs(realized - float(scen[n]["price_low"])),
                                              abs(realized - float(scen[n]["price_high"]))))
    brier = sum((float(scen[n]["probability"]) - (1.0 if n == outcome else 0.0)) ** 2 for n in SCENARIO_NAMES)
    inval = f.get("invalidation_price")
    return {
        "realized_price": round(realized, 4), "realized_move_pct": round(move, 4),
        "direction_hit": direction_hit, "realized_scenario": outcome,
        "inside_any_range": bool(hits), "inside_base_range": contains(scen["base"]),
        "brier_score": round(brier, 4),
        "prob_assigned_to_outcome": float(scen[outcome]["probability"]),
        "invalidation_breached_at_target": (
            None if inval is None else
            (realized < float(inval) if bias == "bullish" else realized > float(inval) if bias == "bearish" else None)
        ),
    }


def get_forecast_track_record(instrument: str | None = None, limit: int = 50) -> dict:
    """Score matured forecasts against realized prices and summarize skill and calibration.
    Open forecasts are listed with their current mark."""
    rows = load_forecasts()
    if instrument:
        inst = config.resolve_instrument(instrument)
        rows = [r for r in rows if inst and r["instrument"] == inst.key]
    rows = rows[-limit:]
    today = datetime.now(timezone.utc).date()
    matured, open_ = [], []
    for f in rows:
        target = date.fromisoformat(f["target_date"])
        if target <= today:
            got = _close_on_or_after(f["yahoo_symbol"], target)
            if got is None:
                open_.append({"id": f["id"], "status": "awaiting price data"})
                continue
            price, px_date = got
            matured.append({"id": f["id"], "instrument": f["instrument"], "created_at": f["created_at"][:10],
                            "target_date": f["target_date"], "price_date": px_date, "bias": f["bias"],
                            "confidence": f["confidence"], **score_forecast(f, price)})
        else:
            cur = _latest_close(f["yahoo_symbol"])
            open_.append({"id": f["id"], "instrument": f["instrument"], "bias": f["bias"],
                          "target_date": f["target_date"], "spot_at_forecast": f["spot_at_forecast"],
                          "current": None if cur is None else round(cur, 4),
                          "move_so_far_pct": None if cur is None else round(cur / float(f["spot_at_forecast"]) - 1, 4)})
    summary: dict = {"total_recorded": len(rows), "matured": len(matured), "open": len(open_)}
    if matured:
        n = len(matured)
        summary.update({
            "direction_hit_rate": round(sum(m["direction_hit"] for m in matured) / n, 3),
            "base_range_hit_rate": round(sum(m["inside_base_range"] for m in matured) / n, 3),
            "any_range_hit_rate": round(sum(m["inside_any_range"] for m in matured) / n, 3),
            "mean_brier_score": round(sum(m["brier_score"] for m in matured) / n, 4),
            "brier_reference": "0 = perfect; uniform 1/3-1/3-1/3 guessing scores ~0.667. Lower is better.",
        })
        # Calibration of stated confidence vs direction hit rate.
        buckets: dict[str, list[bool]] = {}
        for m in matured:
            b = f"{math.floor(float(m['confidence']) * 5) / 5:.1f}-{math.floor(float(m['confidence']) * 5) / 5 + 0.2:.1f}"
            buckets.setdefault(b, []).append(m["direction_hit"])
        summary["confidence_calibration"] = {k: {"n": len(v), "hit_rate": round(sum(v) / len(v), 3)}
                                             for k, v in sorted(buckets.items())}
        if n < 20:
            summary["caution"] = f"Only {n} matured forecasts - far too few to judge skill."
    return {"summary": summary, "matured": matured, "open": open_}
