"""Technical indicators and simple systematic signals. Pure functions over pandas data."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def sma(series: pd.Series, n: int) -> pd.Series:
    return series.rolling(n, min_periods=n).mean()


def ema(series: pd.Series, n: int) -> pd.Series:
    return series.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder's RSI."""
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    avg_loss = loss.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out = 100 - 100 / (1 + rs)
    # No losses in the window -> RSI 100.
    return out.where(avg_loss != 0, 100.0)


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Wilder's Average True Range. df needs High, Low, Close."""
    prev_close = df["Close"].shift(1)
    tr = pd.concat(
        [df["High"] - df["Low"], (df["High"] - prev_close).abs(), (df["Low"] - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std()
    return pd.DataFrame({"mid": mid, "upper": mid + k * sd, "lower": mid - k * sd})


def log_returns(close: pd.Series) -> pd.Series:
    # Non-positive prices (WTI settled at -$37.63 on 2020-04-20) have no log; drop those days.
    ratio = close / close.shift(1)
    return np.log(ratio.where((close > 0) & (close.shift(1) > 0))).dropna()


def realized_vol(close: pd.Series, n: int) -> float | None:
    """Annualized close-to-close volatility over the last n returns (decimal, e.g. 0.25)."""
    r = log_returns(close)
    if len(r) < n:
        return None
    return float(r.iloc[-n:].std(ddof=1) * math.sqrt(TRADING_DAYS))


def period_return(close: pd.Series, n: int) -> float | None:
    if len(close) <= n:
        return None
    return float(close.iloc[-1] / close.iloc[-1 - n] - 1)


def swing_levels(df: pd.DataFrame, lookback: int = 120, window: int = 5, max_levels: int = 3) -> dict:
    """Nearest swing-high resistance above and swing-low support below the last close."""
    d = df.iloc[-lookback:]
    highs, lows = d["High"], d["Low"]
    span = 2 * window + 1
    is_high = highs == highs.rolling(span, center=True).max()
    is_low = lows == lows.rolling(span, center=True).min()
    last = float(d["Close"].iloc[-1])
    res = sorted({round(float(v), 4) for v in highs[is_high] if v > last})[:max_levels]
    sup = sorted({round(float(v), 4) for v in lows[is_low] if v < last}, reverse=True)[:max_levels]
    return {"resistance": res, "support": sup}


def _clip(x: float) -> float:
    return float(max(-1.0, min(1.0, x)))


def systematic_signals(close: pd.Series) -> dict:
    """Classic CTA-style signals scaled to [-1, 1]. A baseline, not a forecast."""
    out: dict[str, float | None] = {}
    vol = realized_vol(close, 60) or realized_vol(close, 20)
    s50, s200 = sma(close, 50), sma(close, 200)
    last = float(close.iloc[-1])

    if not math.isnan(s200.iloc[-1]) and not math.isnan(s50.iloc[-1]):
        a, b = float(s50.iloc[-1]), float(s200.iloc[-1])
        score = (0.5 if last > b else -0.5) + (0.5 if a > b else -0.5)
        out["trend_ma"] = _clip(score)
    else:
        out["trend_ma"] = None

    def scaled_momentum(n: int) -> float | None:
        r = period_return(close, n)
        if r is None or not vol:
            return None
        return _clip(math.tanh(math.log1p(r) / (vol * math.sqrt(n / TRADING_DAYS))))

    out["momentum_3m"] = scaled_momentum(63)
    # 12-1 time-series momentum: 12-month return skipping the most recent month.
    if len(close) > 252 and vol:
        r = float(close.iloc[-22] / close.iloc[-253] - 1)
        out["tsmom_12_1"] = _clip(math.tanh(math.log1p(r) / (vol * math.sqrt(231 / TRADING_DAYS))))
    else:
        out["tsmom_12_1"] = None

    m20 = sma(close, 20).iloc[-1]
    sd20 = close.rolling(20).std().iloc[-1]
    if sd20 and not math.isnan(sd20):
        z = (last - float(m20)) / float(sd20)
        out["mean_reversion_20d"] = _clip(-math.tanh(z / 2))
        out["zscore_20d"] = round(z, 2)
    else:
        out["mean_reversion_20d"] = None

    trend_parts = [v for k, v in out.items() if k in ("trend_ma", "momentum_3m", "tsmom_12_1") and v is not None]
    out["trend_composite"] = round(sum(trend_parts) / len(trend_parts), 3) if trend_parts else None
    return {k: (round(v, 3) if isinstance(v, float) else v) for k, v in out.items()}


def summarize(df: pd.DataFrame) -> dict:
    """Full indicator summary for an OHLC frame (daily bars)."""
    close = df["Close"].dropna()
    last = float(close.iloc[-1])
    m = macd(close).iloc[-1]
    bb = bollinger(close).iloc[-1]
    a = atr(df).iloc[-1]
    s20, s50, s200 = sma(close, 20).iloc[-1], sma(close, 50).iloc[-1], sma(close, 200).iloc[-1]
    window = close.iloc[-252:]

    def r(x, nd=4):
        return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), nd)

    if not math.isnan(s200) and not math.isnan(s50):
        if last > s50 > s200:
            regime = "uptrend (price > 50d > 200d)"
        elif last < s50 < s200:
            regime = "downtrend (price < 50d < 200d)"
        else:
            regime = "mixed / range"
    else:
        regime = "insufficient history"

    return {
        "last_close": r(last),
        "returns": {
            "1d": r(period_return(close, 1)), "1w": r(period_return(close, 5)),
            "1m": r(period_return(close, 21)), "3m": r(period_return(close, 63)),
            "6m": r(period_return(close, 126)), "1y": r(period_return(close, 252)),
        },
        "range_52w": {"high": r(window.max()), "low": r(window.min()),
                      "pct_from_high": r(last / window.max() - 1), "pct_from_low": r(last / window.min() - 1)},
        "moving_averages": {"sma20": r(s20), "sma50": r(s50), "sma200": r(s200)},
        "regime": regime,
        "rsi14": r(rsi(close).iloc[-1], 1),
        "macd": {"line": r(m["macd"]), "signal": r(m["signal"]), "hist": r(m["hist"])},
        "bollinger20": {"upper": r(bb["upper"]), "mid": r(bb["mid"]), "lower": r(bb["lower"])},
        "atr14": r(a), "atr14_pct": r(a / last if a else None),
        "realized_vol": {"20d": r(realized_vol(close, 20)), "60d": r(realized_vol(close, 60)),
                         "1y": r(realized_vol(close, 252))},
        "swing_levels": swing_levels(df),
        "systematic_signals": systematic_signals(close),
    }
