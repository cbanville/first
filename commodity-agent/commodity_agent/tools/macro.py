"""Macro and fundamental data: FRED (no key needed) and EIA weekly petroleum data (free key)."""

from __future__ import annotations

import io
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pandas as pd
import requests

from ..config import DEFAULT_FRED_SERIES, EIA_WEEKLY_SERIES

_TIMEOUT = (10, 30)  # (connect, read) seconds
# Note: FRED's bot filter stalls requests that send browser-like or custom User-Agent strings;
# the library default works, so no User-Agent header is set here.


def _fred_series(series_id: str, years: int = 3) -> pd.Series:
    start = (date.today() - timedelta(days=365 * years + 30)).isoformat()
    url = "https://fred.stlouisfed.org/graph/fredgraph.csv"
    resp = requests.get(url, params={"id": series_id, "cosd": start}, timeout=_TIMEOUT)
    resp.raise_for_status()
    df = pd.read_csv(io.StringIO(resp.text))
    if df.shape[1] < 2:
        raise RuntimeError(f"unexpected FRED response for {series_id}")
    s = pd.to_numeric(df.iloc[:, 1], errors="coerce")  # FRED marks missing values with "."
    s.index = pd.to_datetime(df.iloc[:, 0])
    s = s.dropna()
    if s.empty:
        raise RuntimeError(f"FRED returned no observations for {series_id}")
    return s


def _change(s: pd.Series, days: int) -> float | None:
    cutoff = s.index[-1] - pd.Timedelta(days=days)
    prior = s[s.index <= cutoff]
    if prior.empty:
        return None
    return round(float(s.iloc[-1] - prior.iloc[-1]), 4)


def get_macro_indicators(series_ids: list[str] | None = None) -> dict:
    """Latest values and changes for FRED series (default: real yields, nominal yields,
    breakevens, Fed funds, broad USD). Any FRED series id can be requested."""
    ids = series_ids or list(DEFAULT_FRED_SERIES)
    out, errors = {}, {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {sid: pool.submit(_fred_series, sid) for sid in ids}
    for sid, fut in futures.items():
        try:
            s = fut.result()
        except Exception as exc:  # noqa: BLE001
            errors[sid] = f"{type(exc).__name__}: {exc}"
            continue
        last_year = s[s.index >= s.index[-1] - pd.Timedelta(days=365)]
        out[sid] = {
            "description": DEFAULT_FRED_SERIES.get(sid, ""),
            "last": round(float(s.iloc[-1]), 4),
            "date": s.index[-1].date().isoformat(),
            "chg_1w": _change(s, 7), "chg_1m": _change(s, 30), "chg_3m": _change(s, 91),
            "chg_1y": _change(s, 365),
            "1y_percentile": round(float((last_year < s.iloc[-1]).mean()), 3),
            "1y_range": [round(float(last_year.min()), 4), round(float(last_year.max()), 4)],
        }
    result = {"source": "FRED (St. Louis Fed)", "series": out,
              "reading_guide": ("Gold tends to move inversely to real yields (DFII10) and the USD "
                                "(DTWEXBGS); falling real yields/USD are gold-supportive. A weaker USD "
                                "also tends to support crude. Changes are in the series' own units.")}
    if errors:
        result["errors"] = errors
    return result


def get_eia_petroleum_status() -> dict:
    """Weekly US petroleum balances (crude/Cushing/gasoline/distillate stocks, production,
    refinery utilization) with week-over-week change and comparison to the 5-year average."""
    key = os.environ.get("EIA_API_KEY")
    if not key:
        return {"error": "EIA_API_KEY is not set on the machine running the agent client. "
                         "Get a free key at https://www.eia.gov/opendata/register.php, or fall back to "
                         "web_search for the latest EIA Weekly Petroleum Status Report."}
    out, errors = {}, {}
    for sid, label in EIA_WEEKLY_SERIES.items():
        try:
            resp = requests.get(f"https://api.eia.gov/v2/seriesid/{sid}", params={"api_key": key},
                                timeout=_TIMEOUT)
            resp.raise_for_status()
            rows = resp.json().get("response", {}).get("data", [])
            if not rows:
                raise RuntimeError("no data")
            df = pd.DataFrame(rows)
            df["period"] = pd.to_datetime(df["period"])
            df["value"] = pd.to_numeric(df["value"], errors="coerce")
            s = df.dropna(subset=["value"]).sort_values("period").set_index("period")["value"]
            last_dt = s.index[-1]
            # 5-year average for the same week of year (previous five years).
            same_week = [s[(s.index >= last_dt - pd.DateOffset(years=y) - pd.Timedelta(days=3)) &
                           (s.index <= last_dt - pd.DateOffset(years=y) + pd.Timedelta(days=3))]
                         for y in range(1, 6)]
            hist = [float(x.iloc[0]) for x in same_week if not x.empty]
            avg5 = sum(hist) / len(hist) if len(hist) >= 3 else None
            out[sid] = {
                "description": label,
                "week_ending": last_dt.date().isoformat(),
                "last": float(s.iloc[-1]),
                "wow_change": float(s.iloc[-1] - s.iloc[-2]) if len(s) > 1 else None,
                "4wk_change": float(s.iloc[-1] - s.iloc[-5]) if len(s) > 4 else None,
                "vs_5y_avg_same_week": round(float(s.iloc[-1] - avg5), 1) if avg5 else None,
                "vs_5y_avg_pct": round(float(s.iloc[-1] / avg5 - 1), 4) if avg5 else None,
            }
        except Exception as exc:  # noqa: BLE001
            errors[sid] = str(exc)
    result = {"source": "EIA Weekly Petroleum Status Report (API v2)", "series": out,
              "reading_guide": ("Crude draws (negative wow_change) and stocks below the 5y average are "
                                "bullish for prices; builds and surplus vs. 5y are bearish. Cushing levels "
                                "matter most for the WTI front spreads.")}
    if errors:
        result["errors"] = errors
    return result
