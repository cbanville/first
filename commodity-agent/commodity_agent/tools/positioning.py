"""CFTC Commitments of Traders (disaggregated, futures only) via the CFTC public Socrata API."""

from __future__ import annotations

import re

import pandas as pd
import requests

from ..config import resolve_instrument

_URL = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"
_TIMEOUT = (10, 45)  # (connect, read) seconds


def _find(row_keys: list[str], *patterns: str) -> str | None:
    """Locate a column by regex. The dataset's field names have a few historical quirks
    (e.g. a doubled underscore in the swap-dealer short column), so match loosely."""
    for pat in patterns:
        rx = re.compile(pat)
        for k in row_keys:
            if rx.fullmatch(k):
                return k
    return None


def _num(df: pd.DataFrame, col: str | None) -> pd.Series:
    if not col:
        return pd.Series([float("nan")] * len(df), index=df.index)
    return pd.to_numeric(df[col], errors="coerce")


def get_cot_positioning(instrument: str, weeks: int = 156) -> dict:
    """Managed-money (speculator), producer/merchant and swap-dealer net positions with
    weekly changes and where today's speculative positioning sits in its 3-year range."""
    inst = resolve_instrument(instrument)
    if not inst or not inst.cot_code:
        raise ValueError(f"no CFTC contract code configured for {instrument!r}")
    params = {
        "cftc_contract_market_code": inst.cot_code,
        "$order": "report_date_as_yyyy_mm_dd DESC",
        "$limit": str(weeks),
    }
    resp = requests.get(_URL, params=params, timeout=_TIMEOUT)
    resp.raise_for_status()
    rows = resp.json()
    if not rows:
        raise RuntimeError(f"CFTC returned no rows for code {inst.cot_code}")
    df = pd.DataFrame(rows)
    keys = list(df.columns)
    date_col = _find(keys, r"report_date_as_yyyy_mm_dd")
    df["date"] = pd.to_datetime(df[date_col])
    df = df.sort_values("date").reset_index(drop=True)

    oi = _num(df, _find(keys, r"open_interest_all"))
    mm_l = _num(df, _find(keys, r"m_money_positions_long_all", r"m_money_positions_long.*"))
    mm_s = _num(df, _find(keys, r"m_money_positions_short_all", r"m_money_positions_short.*"))
    pm_l = _num(df, _find(keys, r"prod_merc_positions_long_all", r"prod_merc_positions_long.*"))
    pm_s = _num(df, _find(keys, r"prod_merc_positions_short_all", r"prod_merc_positions_short.*"))
    sw_l = _num(df, _find(keys, r"swap_positions_long_all", r"swap_+positions_long.*"))
    sw_s = _num(df, _find(keys, r"swap_+positions_short_all", r"swap_+positions_short.*"))

    mm_net = mm_l - mm_s
    mm_pct_oi = mm_net / oi
    last = len(df) - 1

    def wk(series: pd.Series, n: int = 1):
        return float(series.iloc[last] - series.iloc[last - n]) if last - n >= 0 else None

    pctile = float((mm_net < mm_net.iloc[last]).mean())
    z = float((mm_net.iloc[last] - mm_net.mean()) / mm_net.std()) if mm_net.std() else None
    recent = [
        {"date": d.date().isoformat(), "mm_net": int(n), "mm_long": int(lo), "mm_short": int(sh)}
        for d, n, lo, sh in zip(df["date"].iloc[-8:], mm_net.iloc[-8:], mm_l.iloc[-8:], mm_s.iloc[-8:])
    ]
    return {
        "instrument": inst.name,
        "market": df.get("market_and_exchange_names", pd.Series([""])).iloc[last],
        "report_date": df["date"].iloc[last].date().isoformat(),
        "timing_note": "Positions as of Tuesday; published the following Friday 3:30pm ET.",
        "open_interest": int(oi.iloc[last]),
        "managed_money": {
            "long": int(mm_l.iloc[last]), "short": int(mm_s.iloc[last]), "net": int(mm_net.iloc[last]),
            "net_pct_of_oi": round(float(mm_pct_oi.iloc[last]), 4),
            "net_change_1w": wk(mm_net), "net_change_4w": wk(mm_net, 4),
            "net_percentile_in_window": round(pctile, 3),
            "net_zscore_in_window": round(z, 2) if z is not None else None,
            "window_weeks": len(df),
        },
        "producer_merchant_net": int(pm_l.iloc[last] - pm_s.iloc[last]) if not pd.isna(pm_l.iloc[last]) else None,
        "swap_dealer_net": int(sw_l.iloc[last] - sw_s.iloc[last]) if not pd.isna(sw_l.iloc[last]) else None,
        "recent_weeks": recent,
        "reading_guide": ("Extreme managed-money net long (high percentile) = crowded; vulnerable to "
                          "long liquidation on bad news (contrarian bearish). Extreme net short = "
                          "short-covering rally risk. Positioning is a timing/asymmetry input, not a "
                          "standalone signal."),
    }
