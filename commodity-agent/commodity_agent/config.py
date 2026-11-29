"""Static configuration: instruments, data-source codes, paths and agent settings."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = Path(os.environ.get("COMMODITY_AGENT_STATE", PROJECT_ROOT / ".agent_state.json"))
JOURNAL_FILE = Path(os.environ.get("COMMODITY_AGENT_JOURNAL", PROJECT_ROOT / "journal" / "forecasts.jsonl"))
REPORTS_DIR = Path(os.environ.get("COMMODITY_AGENT_REPORTS", PROJECT_ROOT / "reports"))

MODEL = os.environ.get("COMMODITY_AGENT_MODEL", "claude-opus-5-5")
# Research and trade construction are reasoning-heavy; Opus 5.5 defaults to "medium".
EFFORT = os.environ.get("COMMODITY_AGENT_EFFORT", "high")
AGENT_NAME = "Commodity Strategist (Oil & Gold)"
ENVIRONMENT_NAME = "commodity-strategist-env"

# Hard spend cap per session, in USD (enforced by the platform at list prices).
DEFAULT_SESSION_BUDGET_USD = float(os.environ.get("COMMODITY_AGENT_BUDGET_USD", "10"))

# Annual risk-free rate used when a tool is not given one explicitly.
DEFAULT_RISK_FREE_RATE = float(os.environ.get("COMMODITY_AGENT_RISK_FREE", "0.04"))

MONTH_CODES = "FGHJKMNQUVXZ"  # Jan..Dec futures month codes


@dataclass(frozen=True)
class Instrument:
    key: str
    name: str
    yahoo: str                 # continuous front-month symbol on Yahoo Finance
    unit: str
    multiplier: float          # contract size (units per futures contract)
    curve_root: str | None     # root for specific contract months, e.g. "CL" -> CLF27.NYM
    curve_exchange: str | None  # Yahoo exchange suffix for contract months
    listed_months: str         # month codes that trade actively
    cot_code: str | None       # CFTC contract market code (disaggregated report)
    options_proxy: str | None  # liquid US-listed ETF whose options proxy the commodity's vol
    vol_index: str | None      # CBOE implied-vol index on Yahoo, if one exists


INSTRUMENTS: dict[str, Instrument] = {
    "wti": Instrument("wti", "WTI Crude Oil (NYMEX)", "CL=F", "USD/bbl", 1000, "CL", "NYM",
                      MONTH_CODES, "067651", "USO", "^OVX"),
    "brent": Instrument("brent", "Brent Crude Oil", "BZ=F", "USD/bbl", 1000, "BZ", "NYM",
                        MONTH_CODES, "06765T", "BNO", "^OVX"),
    "gold": Instrument("gold", "Gold (COMEX)", "GC=F", "USD/oz", 100, "GC", "CMX",
                       "GJMQVZ", "088691", "GLD", "^GVZ"),
    "silver": Instrument("silver", "Silver (COMEX)", "SI=F", "USD/oz", 5000, "SI", "CMX",
                         "HKNUZ", "084691", "SLV", None),
    "natgas": Instrument("natgas", "Henry Hub Natural Gas (NYMEX)", "NG=F", "USD/MMBtu", 10000, "NG", "NYM",
                         MONTH_CODES, "023651", "UNG", None),
    "copper": Instrument("copper", "Copper (COMEX)", "HG=F", "USD/lb", 25000, "HG", "CMX",
                         "HKNUZ", "085692", "CPER", None),
}

# Cross-asset context series on Yahoo Finance.
CONTEXT_SYMBOLS: dict[str, str] = {
    "dxy": "DX-Y.NYB",     # US Dollar Index
    "us10y": "^TNX",       # 10y Treasury yield (%)
    "spx": "^GSPC",
    "vix": "^VIX",
    "ovx": "^OVX",         # CBOE crude oil volatility index
    "gvz": "^GVZ",         # CBOE gold volatility index
}

# FRED series pulled by default for the macro dashboard.
DEFAULT_FRED_SERIES: dict[str, str] = {
    "DFII10": "10y TIPS real yield (%)",
    "DGS10": "10y Treasury nominal yield (%)",
    "DGS2": "2y Treasury yield (%)",
    "T10YIE": "10y breakeven inflation (%)",
    "DFF": "Effective Fed funds rate (%)",
    "DTWEXBGS": "Broad trade-weighted USD index",
}

# EIA weekly petroleum status report series (API v2 'seriesid' route). Needs EIA_API_KEY.
EIA_WEEKLY_SERIES: dict[str, str] = {
    "PET.WCESTUS1.W": "US commercial crude stocks ex-SPR (kbbl)",
    "PET.W_EPC0_SAX_YCUOK_MBBL.W": "Cushing, OK crude stocks (kbbl)",
    "PET.WGTSTUS1.W": "US total motor gasoline stocks (kbbl)",
    "PET.WDISTUS1.W": "US distillate fuel oil stocks (kbbl)",
    "PET.WCSSTUS1.W": "US SPR crude stocks (kbbl)",
    "PET.WCRFPUS2.W": "US field crude production (kb/d)",
    "PET.WPULEUS3.W": "US refinery utilization (%)",
}

# Sites the agent's web_search / web_fetch may use under the default 'limited' networking.
# Edit freely, then re-run `python -m commodity_agent setup` to sync the agent.
# Sites that block Claude's crawler are rejected by the API (400) and can't be listed here;
# as of Nov 2026 that includes reuters.com, wsj.com, ft.com, marketwatch.com, barrons.com,
# economist.com and apnews.com.
NEWS_DOMAINS: list[str] = [
    "bloomberg.com", "cnbc.com",
    "oilprice.com", "rigzone.com", "spglobal.com", "argusmedia.com", "iea.org", "opec.org",
    "eia.gov", "energy.gov", "bakerhughes.com",
    "kitco.com", "gold.org", "mining.com", "lbma.org.uk",
    "cmegroup.com", "cftc.gov", "federalreserve.gov", "treasury.gov", "bls.gov", "bea.gov",
    "ecb.europa.eu", "imf.org", "investing.com", "fxstreet.com", "tradingeconomics.com",
]


def resolve_instrument(name: str) -> Instrument | None:
    """Map loose names ("oil", "crude", "GC=F", "xau") to a configured instrument."""
    key = name.strip().lower()
    aliases = {
        "oil": "wti", "crude": "wti", "cl": "wti", "cl=f": "wti", "usoil": "wti",
        "bz": "brent", "bz=f": "brent", "ukoil": "brent",
        "gc": "gold", "gc=f": "gold", "xau": "gold", "xauusd": "gold",
        "si": "silver", "si=f": "silver", "xag": "silver",
        "ng": "natgas", "ng=f": "natgas", "gas": "natgas", "natural gas": "natgas",
        "hg": "copper", "hg=f": "copper",
    }
    key = aliases.get(key, key)
    return INSTRUMENTS.get(key)
