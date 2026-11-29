"""Market data from Yahoo Finance (via yfinance): prices, futures curves, options chains.

Yahoo futures quotes are typically delayed 10-15 minutes. Every result carries an `as_of`
timestamp so the agent can state data freshness.
"""

from __future__ import annotations

import math
import time
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd

from .. import config
from ..config import CONTEXT_SYMBOLS, MONTH_CODES, Instrument, resolve_instrument
from . import options_math, technicals

_CACHE: dict[tuple, tuple[float, object]] = {}
_TTL_SECONDS = 300


def _cached(key: tuple, fn):
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < _TTL_SECONDS:
        return hit[1]
    val = fn()
    _CACHE[key] = (time.time(), val)
    return val


def _yf():
    import logging

    import yfinance as yf  # imported lazily so pure-math tests don't need network libs
    # yfinance logs every missing contract month (expected when probing the curve); keep the
    # agent's console readable. Failures still surface as exceptions/empty frames.
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    return yf


def history(symbol: str, period: str = "2y", interval: str = "1d") -> pd.DataFrame:
    """OHLCV history with a tz-naive DatetimeIndex. Raises if Yahoo returns nothing."""
    def fetch():
        df = _yf().Ticker(symbol).history(period=period, interval=interval, auto_adjust=False)
        if df is None or df.empty:
            raise RuntimeError(f"no price data returned for {symbol!r}")
        df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
        if getattr(df.index, "tz", None) is not None:
            df.index = df.index.tz_localize(None)
        return df
    return _cached(("hist", symbol, period, interval), fetch)


def _symbol_for(name: str) -> tuple[str, Instrument | None]:
    inst = resolve_instrument(name)
    if inst:
        return inst.yahoo, inst
    key = name.strip().lower()
    if key in CONTEXT_SYMBOLS:
        return CONTEXT_SYMBOLS[key], None
    return name.strip(), None  # treat as a raw Yahoo symbol


def _as_of(df: pd.DataFrame) -> str:
    return pd.Timestamp(df.index[-1]).isoformat()


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

def get_market_snapshot(instrument: str) -> dict:
    """Price, performance, technicals, volatility, systematic signals and cross-asset context."""
    symbol, inst = _symbol_for(instrument)
    df = history(symbol, "2y", "1d")
    out = {
        "instrument": inst.name if inst else symbol,
        "symbol": symbol,
        "unit": inst.unit if inst else None,
        "as_of": _as_of(df),
        "data_note": "Yahoo Finance; futures quotes are delayed ~10-15 min; daily bars.",
        **technicals.summarize(df),
    }

    # Implied vol index (OVX for crude, GVZ for gold) vs realized vol -> volatility risk premium.
    if inst and inst.vol_index:
        try:
            vix = history(inst.vol_index, "1y", "1d")["Close"]
            iv_now = float(vix.iloc[-1]) / 100
            rv20 = out["realized_vol"]["20d"]
            out["implied_vol_index"] = {
                "symbol": inst.vol_index, "level": round(iv_now * 100, 2),
                "1y_percentile": round(float((vix < vix.iloc[-1]).mean()), 3),
                "1m_change_pts": round(float(vix.iloc[-1] - vix.iloc[-22]), 2) if len(vix) > 22 else None,
                "implied_minus_realized_20d": round(iv_now - rv20, 4) if rv20 else None,
            }
        except Exception as exc:  # noqa: BLE001 - context is optional
            out["implied_vol_index"] = {"error": str(exc)}

    # 60-day correlation of daily returns with key macro assets.
    corr = {}
    base = technicals.log_returns(df["Close"])
    for label in ("dxy", "us10y", "spx"):
        try:
            other = history(CONTEXT_SYMBOLS[label], "2y", "1d")["Close"]
            o = other.pct_change() if label != "us10y" else other.diff()
            joined = pd.concat([base, o], axis=1, join="inner").dropna().iloc[-60:]
            if len(joined) > 30:
                corr[label] = round(float(joined.corr().iloc[0, 1]), 3)
        except Exception:  # noqa: BLE001
            continue
    out["corr_60d"] = corr
    return out


def get_price_history(instrument: str, period: str = "6mo", interval: str = "1d", max_rows: int = 130) -> dict:
    """Compact OHLC table. Long series are down-sampled to at most max_rows rows."""
    symbol, inst = _symbol_for(instrument)
    df = history(symbol, period, interval)
    if len(df) > max_rows:
        step = math.ceil(len(df) / max_rows)
        agg = df.groupby(np.arange(len(df)) // step).agg(
            {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
        agg.index = df.index[::step][: len(agg)]
        df = agg
    rows = [
        {"t": pd.Timestamp(i).strftime("%Y-%m-%d %H:%M" if interval[-1] in "mh" else "%Y-%m-%d"),
         "o": round(float(r.Open), 4), "h": round(float(r.High), 4), "l": round(float(r.Low), 4),
         "c": round(float(r.Close), 4), "v": int(r.Volume) if not math.isnan(r.Volume) else None}
        for i, r in df.iterrows()
    ]
    return {"symbol": symbol, "instrument": inst.name if inst else symbol, "interval": interval,
            "as_of": _as_of(df), "bars": rows}


def _contract_months(inst: Instrument, today: date, count: int) -> list[tuple[str, date]]:
    out = []
    y, m = today.year, today.month
    while len(out) < count:
        code = MONTH_CODES[m - 1]
        if code in inst.listed_months:
            out.append((f"{inst.curve_root}{code}{str(y)[-2:]}.{inst.curve_exchange}", date(y, m, 1)))
        m += 1
        if m > 12:
            m, y = 1, y + 1
    return out


def get_futures_curve(instrument: str, contracts: int = 12) -> dict:
    """Term structure from individual contract months: contango/backwardation and roll yield."""
    inst = resolve_instrument(instrument)
    if not inst or not inst.curve_root:
        raise ValueError(f"no futures curve configured for {instrument!r}; use one of {list(config.INSTRUMENTS)}")
    candidates = _contract_months(inst, date.today(), contracts + 3)
    points = []
    yf = _yf()
    for ticker, month in candidates:
        try:
            df = yf.Ticker(ticker).history(period="10d", interval="1d", auto_adjust=False)
        except Exception:  # noqa: BLE001
            continue
        if df is None or df.empty:
            continue
        last_ts = pd.Timestamp(df.index[-1]).tz_localize(None) if df.index.tz is not None else pd.Timestamp(df.index[-1])
        if (pd.Timestamp.now() - last_ts).days > 6:  # expired or not trading
            continue
        points.append({"contract": ticker, "delivery_month": month.strftime("%Y-%m"),
                       "last": round(float(df["Close"].iloc[-1]), 4), "as_of": last_ts.date().isoformat(),
                       "volume": int(df["Volume"].iloc[-1]) if not math.isnan(df["Volume"].iloc[-1]) else None})
        if len(points) >= contracts:
            break
    if len(points) < 2:
        raise RuntimeError(f"could not build a curve for {inst.name}: too few contract quotes from Yahoo")

    front = points[0]["last"]

    def months_between(a: str, b: str) -> int:
        ya, ma = map(int, a.split("-"))
        yb, mb = map(int, b.split("-"))
        return (yb - ya) * 12 + (mb - ma)

    for p in points:
        p["spread_vs_front"] = round(p["last"] - front, 4)
    # Near expiry the first listed month trades thinly; name the most active of the first three.
    vols = [(p["volume"] or 0) for p in points[:3]]
    active = points[vols.index(max(vols))]["contract"] if any(vols) else points[0]["contract"]
    m1, m2 = points[0], points[1]
    last = points[-1]
    gap = months_between(m1["delivery_month"], last["delivery_month"]) or 1
    annual_roll = (front / last["last"]) ** (12 / gap) - 1  # >0 in backwardation
    structure = "backwardation" if m2["last"] < m1["last"] else "contango"
    return {
        "instrument": inst.name,
        "structure_front": structure,
        "most_active_contract": active,
        "front_expiry_note": (None if active == points[0]["contract"] else
                              f"{points[0]['contract']} is near expiry and thinly traded; {active} is the "
                              "active contract. Spreads involving the expiring month can be distorted."),
        "m1_m2_spread": round(m1["last"] - m2["last"], 4),
        "front_vs_last_spread": round(front - last["last"], 4),
        "annualized_roll_yield_long": round(annual_roll, 4),
        "interpretation": ("Backwardation (front > deferred) usually signals a tight prompt market and "
                           "pays a long holder positive roll yield; contango signals ample supply/storage "
                           "and a negative roll for longs. For gold, mild contango ~ financing cost is normal."),
        "curve": points,
    }


def get_options_snapshot(instrument: str, max_expiries: int = 6, risk_free_rate: float | None = None) -> dict:
    """Implied-vol term structure, skew, expected moves and put/call activity from the
    options chain of the instrument's liquid ETF proxy (USO for crude, GLD for gold, ...).

    IVs are re-solved from bid/ask mid prices with Black-Scholes (ETFs pay no dividend here).
    """
    inst = resolve_instrument(instrument)
    proxy = inst.options_proxy if inst else instrument.upper()
    r = config.DEFAULT_RISK_FREE_RATE if risk_free_rate is None else risk_free_rate
    tk = _yf().Ticker(proxy)
    expiries = list(tk.options or [])
    if not expiries:
        raise RuntimeError(f"no option expiries available for {proxy}")
    spot_df = history(proxy, "5d", "1d")
    spot = float(spot_df["Close"].iloc[-1])
    today = datetime.now(timezone.utc).date()

    selected = []
    for e in expiries:
        dte = (date.fromisoformat(e) - today).days
        if dte >= 5:
            selected.append((e, dte))
    # Spread the picks across the curve: nearest few plus some further out.
    if len(selected) > max_expiries:
        idx = sorted(set(np.linspace(0, min(len(selected) - 1, 3 * max_expiries), max_expiries).astype(int)))
        selected = [selected[i] for i in idx]

    term = []
    tot = {"call_vol": 0, "put_vol": 0, "call_oi": 0, "put_oi": 0}
    for e, dte in selected:
        chain = tk.option_chain(e)
        t = dte / 365.0
        rows = {}
        for kind, frame in (("call", chain.calls), ("put", chain.puts)):
            frame = frame.copy()
            tot[f"{kind}_vol"] += int(np.nansum(frame["volume"].to_numpy(dtype=float)))
            tot[f"{kind}_oi"] += int(np.nansum(frame["openInterest"].to_numpy(dtype=float)))
            frame = frame[(frame["bid"] > 0) & (frame["ask"] > 0)]
            frame["mid"] = (frame["bid"] + frame["ask"]) / 2
            frame["iv"] = [options_math.implied_vol(kind, m, spot, k, t, r, "bs")
                           for m, k in zip(frame["mid"], frame["strike"])]
            frame = frame.dropna(subset=["iv"])
            frame["delta"] = [options_math.greeks(kind, spot, k, t, v, r, "bs")["delta"]
                              for k, v in zip(frame["strike"], frame["iv"])]
            rows[kind] = frame
        calls, puts = rows["call"], rows["put"]
        if calls.empty or puts.empty:
            continue
        atm_k = float(calls.iloc[(calls["strike"] - spot).abs().argsort()].iloc[0]["strike"])
        c_atm = calls[calls["strike"] == atm_k]
        p_atm = puts[puts["strike"] == atm_k]
        atm_ivs = [float(x["iv"].iloc[0]) for x in (c_atm, p_atm) if not x.empty]
        atm_iv = sum(atm_ivs) / len(atm_ivs)
        straddle = (float(c_atm["mid"].iloc[0]) if not c_atm.empty else 0) + \
                   (float(p_atm["mid"].iloc[0]) if not p_atm.empty else 0)
        c25 = calls.iloc[(calls["delta"] - 0.25).abs().argsort()].iloc[0]
        p25 = puts.iloc[(puts["delta"] + 0.25).abs().argsort()].iloc[0]
        term.append({
            "expiry": e, "dte": dte, "atm_strike": atm_k, "atm_iv": round(atm_iv, 4),
            "expected_move_1sd_pct": round(atm_iv * math.sqrt(t), 4),
            "straddle_mid_pct_of_spot": round(straddle / spot, 4) if straddle else None,
            "call25_iv": round(float(c25["iv"]), 4), "put25_iv": round(float(p25["iv"]), 4),
            "risk_reversal_25d": round(float(c25["iv"] - p25["iv"]), 4),
            "butterfly_25d": round(float((c25["iv"] + p25["iv"]) / 2 - atm_iv), 4),
        })
    if not term:
        raise RuntimeError(f"options chain for {proxy} had no usable quotes")
    return {
        "underlying_proxy": proxy,
        "for_instrument": inst.name if inst else proxy,
        "proxy_spot": round(spot, 4),
        "as_of": _as_of(spot_df),
        "risk_free_rate_used": r,
        "term_structure": term,
        "put_call_volume_ratio": round(tot["put_vol"] / tot["call_vol"], 3) if tot["call_vol"] else None,
        "put_call_oi_ratio": round(tot["put_oi"] / tot["call_oi"], 3) if tot["call_oi"] else None,
        "how_to_read": ("risk_reversal_25d > 0: calls bid over puts (upside fear/demand); < 0: downside "
                        "protection bid. Rising ATM IV with falling price = stress. ETF-proxy IV tracks the "
                        "commodity's front-month vol closely but not exactly (USO roll effects)."),
    }


def compute_price_distribution(instrument: str | None = None, spot: float | None = None,
                               vol: float | None = None, horizons_days: list[int] | None = None,
                               levels: list[float] | None = None) -> dict:
    """Market-implied, realized-vol and historical (empirical) price ranges at each horizon.

    This is the quantitative baseline the agent's own view should be compared against.
    """
    horizons_days = horizons_days or [5, 21, 63]
    result: dict = {"horizons_trading_days": horizons_days}
    close = None
    if instrument:
        symbol, inst = _symbol_for(instrument)
        df = history(symbol, "10y", "1d")
        close = df["Close"].dropna()
        spot = spot or float(close.iloc[-1])
        result["instrument"] = inst.name if inst else symbol
        result["as_of"] = _as_of(df)
        rv = technicals.realized_vol(close, 60)
        implied = None
        if vol is None and inst and inst.vol_index:
            try:
                implied = float(history(inst.vol_index, "1mo", "1d")["Close"].iloc[-1]) / 100
            except Exception:  # noqa: BLE001
                implied = None
        vols = {"implied": vol or implied, "realized_60d": rv}
    else:
        if spot is None or vol is None:
            raise ValueError("pass an instrument, or both spot and vol")
        vols = {"implied": vol}
    result["spot"] = round(float(spot), 4)
    result["vols_used"] = {k: (round(v, 4) if v else None) for k, v in vols.items()}

    by_method: dict = {}
    for label, v in vols.items():
        if v:
            by_method[label] = {str(h): options_math.price_distribution(spot, v, h, levels) for h in horizons_days}
    if close is not None and len(close) > 300:
        log_close = np.log(close.where(close > 0))  # negative-price days (Apr 2020 WTI) excluded
        lr = log_close.diff().dropna()
        emp = {}
        for h in horizons_days:
            hr = (log_close.shift(-h) - log_close).dropna()
            qs = np.quantile(hr, [0.05, 0.16, 0.25, 0.5, 0.75, 0.84, 0.95])
            row = {"percentiles": {f"p{p}": round(float(spot * math.exp(q)), 4)
                                   for p, q in zip((5, 16, 25, 50, 75, 84, 95), qs)},
                   "sample_years": round(len(lr) / 252, 1)}
            if levels:
                row["prob_above"] = {str(lv): round(float((spot * np.exp(hr) > lv).mean()), 4) for lv in levels}
            emp[str(h)] = row
        by_method["historical_empirical"] = emp
    result["distributions"] = by_method
    result["note"] = ("'implied' uses the CBOE vol index (OVX/GVZ) or the vol you passed - it is the "
                      "options market's own forecast of dispersion. 'historical_empirical' bootstraps "
                      "overlapping N-day returns from ~10y of history and captures fat tails and drift "
                      "of that period. Probabilities are for the price AT the horizon, not touching.")
    return result


def analyze_option_strategy(implied_vol: float, **kwargs) -> dict:
    return options_math.analyze_strategy(implied_vol_=implied_vol, **kwargs)
