"""Option pricing (Black-76 for futures, Black-Scholes for ETFs/spot), Greeks, implied vol,
and a multi-leg strategy analyzer. No network access; safe to unit test."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

DAYS_PER_YEAR = 365.0


def _d1d2(f: float, k: float, t: float, sigma: float) -> tuple[float, float]:
    vs = sigma * math.sqrt(t)
    d1 = (math.log(f / k) + 0.5 * vs * vs) / vs
    return d1, d1 - vs


def price(kind: str, underlying: float, strike: float, t: float, sigma: float, r: float,
          model: str = "black76") -> float:
    """Option premium per unit of underlying.

    model="black76": underlying is a futures price (options on futures).
    model="bs": underlying is a spot/ETF price with no dividends.
    """
    kind = kind.lower()
    if t <= 0 or sigma <= 0:
        intrinsic = max(0.0, underlying - strike) if kind == "call" else max(0.0, strike - underlying)
        return intrinsic
    fwd = underlying if model == "black76" else underlying * math.exp(r * t)
    d1, d2 = _d1d2(fwd, strike, t, sigma)
    df = math.exp(-r * t)
    if kind == "call":
        return df * (fwd * norm.cdf(d1) - strike * norm.cdf(d2))
    return df * (strike * norm.cdf(-d2) - fwd * norm.cdf(-d1))


def greeks(kind: str, underlying: float, strike: float, t: float, sigma: float, r: float,
           model: str = "black76") -> dict:
    """Delta, gamma, vega (per 1 vol point), theta (per calendar day) per unit of underlying."""
    kind = kind.lower()
    if t <= 0 or sigma <= 0:
        itm = (underlying > strike) if kind == "call" else (underlying < strike)
        return {"delta": (1.0 if kind == "call" else -1.0) if itm else 0.0, "gamma": 0.0, "vega": 0.0, "theta": 0.0}
    fwd = underlying if model == "black76" else underlying * math.exp(r * t)
    d1, d2 = _d1d2(fwd, strike, t, sigma)
    df = math.exp(-r * t)
    sqrt_t = math.sqrt(t)
    pdf = norm.pdf(d1)
    if model == "black76":
        delta = df * norm.cdf(d1) if kind == "call" else -df * norm.cdf(-d1)
        gamma = df * pdf / (underlying * sigma * sqrt_t)
        vega = underlying * df * pdf * sqrt_t
        p = price(kind, underlying, strike, t, sigma, r, model)
        theta = -(underlying * df * pdf * sigma) / (2 * sqrt_t) + r * p
    else:
        delta = norm.cdf(d1) if kind == "call" else norm.cdf(d1) - 1
        gamma = pdf / (underlying * sigma * sqrt_t)
        vega = underlying * pdf * sqrt_t
        if kind == "call":
            theta = -(underlying * pdf * sigma) / (2 * sqrt_t) - r * strike * df * norm.cdf(d2)
        else:
            theta = -(underlying * pdf * sigma) / (2 * sqrt_t) + r * strike * df * norm.cdf(-d2)
    return {"delta": delta, "gamma": gamma, "vega": vega / 100.0, "theta": theta / DAYS_PER_YEAR}


def implied_vol(kind: str, premium: float, underlying: float, strike: float, t: float, r: float,
                model: str = "black76") -> float | None:
    """Solve for the volatility that reproduces `premium`. None if no solution in [0.1%, 500%]."""
    if t <= 0 or premium <= 0:
        return None
    lo, hi = 1e-3, 5.0
    f = lambda s: price(kind, underlying, strike, t, s, r, model) - premium  # noqa: E731
    try:
        if f(lo) > 0 or f(hi) < 0:
            return None
        return float(brentq(f, lo, hi, xtol=1e-6, maxiter=200))
    except (ValueError, RuntimeError):
        return None


def strike_for_delta(kind: str, target_delta: float, underlying: float, t: float, sigma: float, r: float,
                     model: str = "black76") -> float:
    """Strike whose (undiscounted) delta equals target_delta (use negative values for puts)."""
    fwd = underlying if model == "black76" else underlying * math.exp(r * t)
    vs = sigma * math.sqrt(t)
    if kind == "call":
        d1 = norm.ppf(target_delta)
    else:
        d1 = -norm.ppf(-target_delta)
    return fwd * math.exp(-d1 * vs + 0.5 * vs * vs)


# ---------------------------------------------------------------------------
# Strategy analysis
# ---------------------------------------------------------------------------

@dataclass
class Leg:
    kind: str            # "call" | "put" | "underlying"
    side: str            # "long" | "short"
    quantity: float = 1.0
    strike: float | None = None
    days_to_expiry: float | None = None
    premium: float | None = None   # per unit of underlying; theoretical price used if omitted
    iv: float | None = None        # per-leg implied vol override

    @property
    def sign(self) -> int:
        return 1 if self.side == "long" else -1


def _leg_value(leg: Leg, s: np.ndarray, t_remaining: float, sigma: float, r: float, model: str) -> np.ndarray:
    if leg.kind == "underlying":
        return s
    if t_remaining <= 1e-9:
        return np.maximum(s - leg.strike, 0) if leg.kind == "call" else np.maximum(leg.strike - s, 0)
    return np.array([price(leg.kind, float(x), leg.strike, t_remaining, sigma, r, model) for x in s])


def analyze_strategy(
    underlying_price: float,
    legs: list[dict],
    implied_vol_: float,
    days_to_expiry: float,
    risk_free_rate: float = 0.04,
    model: str = "black76",
    contract_multiplier: float = 1.0,
    view: dict | None = None,
) -> dict:
    """Price a multi-leg position and describe its payoff at the first expiry.

    Probabilities use a driftless lognormal for futures (risk-neutral forward measure) with the
    given implied vol. If `view` = {"expected_price": X, "vol": v} is passed, the expected P&L
    under that subjective distribution is reported too, so the edge vs. the market is explicit.
    """
    if underlying_price <= 0 or implied_vol_ <= 0:
        raise ValueError("underlying_price and implied_vol must be positive")
    if not legs:
        raise ValueError("at least one leg is required")
    parsed: list[Leg] = []
    for raw in legs:
        if not isinstance(raw.get("kind"), str) or not isinstance(raw.get("side"), str):
            raise ValueError(f"each leg needs 'kind' and 'side': {raw}")
        leg = Leg(**{k: raw[k] for k in Leg.__dataclass_fields__ if k in raw})
        leg.kind, leg.side = leg.kind.lower(), leg.side.lower()
        if leg.kind not in ("call", "put", "underlying") or leg.side not in ("long", "short"):
            raise ValueError(f"bad leg {raw}")
        if leg.kind != "underlying" and (leg.strike is None or leg.strike <= 0):
            raise ValueError(f"option leg needs a positive strike: {raw}")
        leg.quantity = float(leg.quantity or 1.0)
        leg.days_to_expiry = float(leg.days_to_expiry or days_to_expiry)
        parsed.append(leg)

    option_dtes = [lg.days_to_expiry for lg in parsed if lg.kind != "underlying"]
    horizon_days = min(option_dtes) if option_dtes else days_to_expiry
    t_h = horizon_days / DAYS_PER_YEAR
    r = risk_free_rate

    # Entry cost and Greeks.
    net_premium = 0.0  # positive = debit paid
    agg = {"delta": 0.0, "gamma": 0.0, "vega": 0.0, "theta": 0.0}
    leg_rows = []
    for lg in parsed:
        sigma = lg.iv or implied_vol_
        t = lg.days_to_expiry / DAYS_PER_YEAR
        if lg.kind == "underlying":
            entry = underlying_price
            g = {"delta": 1.0, "gamma": 0.0, "vega": 0.0, "theta": 0.0}
        else:
            theo = price(lg.kind, underlying_price, lg.strike, t, sigma, r, model)
            entry = lg.premium if lg.premium is not None else theo
            g = greeks(lg.kind, underlying_price, lg.strike, t, sigma, r, model)
            net_premium += lg.sign * lg.quantity * entry
        for k in agg:
            agg[k] += lg.sign * lg.quantity * g[k]
        leg_rows.append({
            "leg": f"{lg.side} {lg.quantity:g} {lg.kind}" + (f" K={lg.strike:g}" if lg.strike else ""),
            "dte": lg.days_to_expiry, "iv": round(sigma, 4),
            "premium_used": round(entry, 4) if lg.kind != "underlying" else None,
            "premium_source": "given" if lg.premium is not None else "theoretical",
            "delta": round(g["delta"], 4),
        })

    def pnl(s: np.ndarray) -> np.ndarray:
        total = np.zeros_like(s, dtype=float)
        for lg in parsed:
            sigma = lg.iv or implied_vol_
            t_rem = max(0.0, (lg.days_to_expiry - horizon_days) / DAYS_PER_YEAR)
            if lg.kind == "underlying":
                total += lg.sign * lg.quantity * (s - underlying_price)
            else:
                entry = lg.premium if lg.premium is not None else price(
                    lg.kind, underlying_price, lg.strike, lg.days_to_expiry / DAYS_PER_YEAR, sigma, r, model)
                total += lg.sign * lg.quantity * (_leg_value(lg, s, t_rem, sigma, r, model) - entry)
        return total

    # Payoff grid: +/- 5 sd plus all strikes.
    sd = implied_vol_ * math.sqrt(max(t_h, 1 / DAYS_PER_YEAR))
    grid = underlying_price * np.exp(np.linspace(-5 * sd, 5 * sd, 801))
    strikes = sorted({lg.strike for lg in parsed if lg.strike})
    grid = np.unique(np.concatenate([grid, np.array(strikes, dtype=float)]))
    grid = grid[grid > 0]
    pl = pnl(grid)

    # As price -> infinity every call (any expiry) behaves like the underlying and puts go to 0,
    # so the asymptotic slope is the net long count of calls + underlying. Bounded extremes are
    # taken over the +/-5 sd grid plus a price of zero (the low end is always bounded).
    up_slope = sum(lg.sign * lg.quantity for lg in parsed if lg.kind in ("call", "underlying"))
    upside_unbounded = up_slope > 1e-12
    upside_unbounded_loss = up_slope < -1e-12
    pl_at_zero = float(pnl(np.array([1e-9]))[0])
    max_profit = None if upside_unbounded else float(max(pl.max(), pl_at_zero))
    max_loss = None if upside_unbounded_loss else float(min(pl.min(), pl_at_zero))

    breakevens = []
    for i in range(len(grid) - 1):
        a, b = pl[i], pl[i + 1]
        if a == 0:
            breakevens.append(float(grid[i]))
        elif a * b < 0:
            breakevens.append(float(grid[i] - a * (grid[i + 1] - grid[i]) / (b - a)))
    breakevens = sorted({round(x, 4) for x in breakevens})

    # Distribution of the underlying at the horizon (quantile sampling).
    q = (np.arange(4000) + 0.5) / 4000
    z = norm.ppf(q)

    def dist(mean_price: float, vol: float) -> np.ndarray:
        return mean_price * np.exp(-0.5 * vol * vol * t_h + vol * math.sqrt(t_h) * z)

    fwd_mean = underlying_price if model == "black76" else underlying_price * math.exp(r * t_h)
    pl_mkt = pnl(dist(fwd_mean, implied_vol_))
    result = {
        "horizon_days": horizon_days,
        "model": model,
        "legs": leg_rows,
        "net_premium_per_unit": round(net_premium, 4),
        "net_premium_type": "debit" if net_premium > 0 else ("credit" if net_premium < 0 else "zero"),
        "contract_multiplier": contract_multiplier,
        "net_premium_total": round(net_premium * contract_multiplier, 2),
        "max_profit_total": "unlimited" if max_profit is None else round(max_profit * contract_multiplier, 2),
        "max_loss_total": "unlimited" if max_loss is None else round(max_loss * contract_multiplier, 2),
        "breakevens_at_horizon": breakevens,
        "greeks_per_unit": {k: round(v, 5) for k, v in agg.items()},
        "greeks_total": {k: round(v * contract_multiplier, 3) for k, v in agg.items()},
        "market_implied": {
            "prob_profit": round(float((pl_mkt > 0).mean()), 4),
            "expected_pnl_total": round(float(pl_mkt.mean()) * contract_multiplier, 2),
            "note": "Under the market's own (implied-vol) distribution the expected P&L of a fairly "
                    "priced position is ~0 before costs. Edge must come from a differing view.",
        },
        "payoff_table_total": [
            {"price": round(float(p), 4), "pnl": round(float(v) * contract_multiplier, 2)}
            for p, v in zip(*_sample_payoff(grid, pl, underlying_price, sd))
        ],
    }
    if view and view.get("expected_price"):
        v_vol = float(view.get("vol") or implied_vol_)
        pl_view = pnl(dist(float(view["expected_price"]), v_vol))
        result["under_your_view"] = {
            "expected_price": view["expected_price"], "vol": v_vol,
            "prob_profit": round(float((pl_view > 0).mean()), 4),
            "expected_pnl_total": round(float(pl_view.mean()) * contract_multiplier, 2),
        }
    return result


def _sample_payoff(grid: np.ndarray, pl: np.ndarray, spot: float, sd: float):
    targets = spot * np.exp(np.array([-2.5, -2, -1.5, -1, -0.5, 0, 0.5, 1, 1.5, 2, 2.5]) * sd)
    idx = [int(np.argmin(np.abs(grid - t))) for t in targets]
    return grid[idx], pl[idx]


def price_distribution(spot: float, vol: float, horizon_days: float, levels: list[float] | None = None,
                       drift: float = 0.0) -> dict:
    """Lognormal price percentiles and level-crossing probabilities at a horizon.

    `vol` is annualized; `horizon_days` are trading days (252/yr). Probabilities are terminal
    (price at the horizon), not touch probabilities; touch probability is roughly 2x for
    levels well away from spot.
    """
    t = horizon_days / 252.0
    s = vol * math.sqrt(t)
    mu = math.log(spot) + (drift - 0.5 * vol * vol) * t
    pct = {f"p{int(p * 100)}": round(math.exp(mu + s * norm.ppf(p)), 4)
           for p in (0.05, 0.16, 0.25, 0.5, 0.75, 0.84, 0.95)}
    out = {"horizon_trading_days": horizon_days, "vol": round(vol, 4), "one_sd_move_pct": round(s, 4),
           "percentiles": pct}
    if levels:
        out["prob_above"] = {str(lv): round(1 - norm.cdf((math.log(lv) - mu) / s), 4) for lv in levels}
    return out
