import math

import pytest

from commodity_agent.tools import options_math as om


def test_black76_put_call_parity():
    f, k, t, r, s = 75.0, 80.0, 0.25, 0.04, 0.35
    c = om.price("call", f, k, t, s, r, "black76")
    p = om.price("put", f, k, t, s, r, "black76")
    assert c - p == pytest.approx(math.exp(-r * t) * (f - k), abs=1e-9)


def test_black_scholes_known_value():
    # Hull's classic example: S=42, K=40, r=10%, sigma=20%, T=0.5 -> call 4.76, put 0.81
    assert om.price("call", 42, 40, 0.5, 0.2, 0.10, "bs") == pytest.approx(4.76, abs=0.01)
    assert om.price("put", 42, 40, 0.5, 0.2, 0.10, "bs") == pytest.approx(0.81, abs=0.01)


@pytest.mark.parametrize("model", ["black76", "bs"])
@pytest.mark.parametrize("kind", ["call", "put"])
def test_implied_vol_round_trip(model, kind):
    prem = om.price(kind, 2650, 2700, 45 / 365, 0.18, 0.04, model)
    iv = om.implied_vol(kind, prem, 2650, 2700, 45 / 365, 0.04, model)
    assert iv == pytest.approx(0.18, abs=1e-5)


def test_greeks_match_finite_differences():
    f, k, t, r, s = 70.0, 72.0, 60 / 365, 0.04, 0.32
    g = om.greeks("call", f, k, t, s, r, "black76")
    h = 1e-3
    up = om.price("call", f + h, k, t, s, r)
    dn = om.price("call", f - h, k, t, s, r)
    assert g["delta"] == pytest.approx((up - dn) / (2 * h), rel=1e-4)
    assert g["gamma"] == pytest.approx((up - 2 * om.price("call", f, k, t, s, r) + dn) / h ** 2, rel=1e-3)
    vega_fd = (om.price("call", f, k, t, s + 1e-4, r) - om.price("call", f, k, t, s - 1e-4, r)) / 2e-4
    assert g["vega"] == pytest.approx(vega_fd / 100, rel=1e-4)
    theta_fd = (om.price("call", f, k, t - 1 / 365, s, r) - om.price("call", f, k, t, s, r))
    assert g["theta"] == pytest.approx(theta_fd, rel=2e-2)


def test_strike_for_delta_inverts():
    k = om.strike_for_delta("call", 0.25, 2600, 30 / 365, 0.16, 0.04, "black76")
    d = om.greeks("call", 2600, k, 30 / 365, 0.16, 0.04, "black76")["delta"] / math.exp(-0.04 * 30 / 365)
    assert d == pytest.approx(0.25, abs=1e-6)


def test_bull_call_spread_bounds_and_breakeven():
    res = om.analyze_strategy(
        underlying_price=70.0,
        legs=[{"kind": "call", "side": "long", "strike": 70},
              {"kind": "call", "side": "short", "strike": 75}],
        implied_vol_=0.30, days_to_expiry=45, contract_multiplier=1000,
    )
    debit = res["net_premium_per_unit"]
    assert res["net_premium_type"] == "debit"
    assert res["max_loss_total"] == pytest.approx(-debit * 1000, abs=1.0)
    assert res["max_profit_total"] == pytest.approx((5 - debit) * 1000, abs=1.0)
    assert res["breakevens_at_horizon"] == [pytest.approx(70 + debit, abs=0.01)]
    assert 0 < res["market_implied"]["prob_profit"] < 1
    # Fairly priced (theoretical) entry -> expected P&L ~ 0 under the market's distribution.
    assert abs(res["market_implied"]["expected_pnl_total"]) < 0.02 * abs(res["net_premium_total"]) + 5


def test_naked_short_call_is_unlimited_loss():
    res = om.analyze_strategy(70.0, [{"kind": "call", "side": "short", "strike": 80}], 0.3, 30)
    assert res["max_loss_total"] == "unlimited"
    assert res["net_premium_type"] == "credit"


def test_long_put_loss_is_premium_and_profit_bounded_by_zero_price():
    res = om.analyze_strategy(2650, [{"kind": "put", "side": "long", "strike": 2600, "premium": 40}],
                              0.18, 30, model="black76", contract_multiplier=100)
    assert res["max_loss_total"] == pytest.approx(-4000, abs=1)
    assert res["max_profit_total"] == pytest.approx((2600 - 40) * 100, rel=1e-3)
    assert res["breakevens_at_horizon"] == [pytest.approx(2560, abs=0.1)]


def test_view_changes_expected_pnl():
    legs = [{"kind": "call", "side": "long", "strike": 2700}]
    bull = om.analyze_strategy(2650, legs, 0.17, 30, view={"expected_price": 2800})
    bear = om.analyze_strategy(2650, legs, 0.17, 30, view={"expected_price": 2550})
    assert bull["under_your_view"]["expected_pnl_total"] > 0 > bear["under_your_view"]["expected_pnl_total"]


def test_futures_leg_pnl_is_linear():
    res = om.analyze_strategy(70.0, [{"kind": "underlying", "side": "long"}], 0.3, 30, contract_multiplier=1000)
    assert res["max_profit_total"] == "unlimited"
    assert res["greeks_total"]["delta"] == pytest.approx(1000)


def test_calendar_spread_values_back_leg_at_front_expiry():
    res = om.analyze_strategy(70.0, [
        {"kind": "call", "side": "short", "strike": 70, "days_to_expiry": 30},
        {"kind": "call", "side": "long", "strike": 70, "days_to_expiry": 90},
    ], 0.3, 30)
    assert res["horizon_days"] == 30
    assert res["net_premium_type"] == "debit"
    # Max profit near the strike at front expiry; bounded loss close to the debit. (It can run
    # slightly past the debit far in the money: Black-76 discounts the deep-ITM back-month call.)
    best = max(res["payoff_table_total"], key=lambda r: r["pnl"])
    assert abs(best["price"] - 70) < 3
    assert isinstance(res["max_loss_total"], float)
    assert -1.2 * res["net_premium_total"] <= res["max_loss_total"] < 0


def test_bad_leg_rejected():
    with pytest.raises(ValueError):
        om.analyze_strategy(70.0, [{"kind": "call", "side": "long"}], 0.3, 30)
    with pytest.raises(ValueError):
        om.analyze_strategy(70.0, [], 0.3, 30)


def test_price_distribution_percentiles_and_probabilities():
    d = om.price_distribution(100.0, 0.30, 21, levels=[100.0, 110.0])
    pct = d["percentiles"]
    assert pct["p5"] < pct["p16"] < pct["p50"] < pct["p84"] < pct["p95"]
    assert d["prob_above"]["100.0"] < 0.5  # lognormal median sits below spot with zero drift
    assert d["prob_above"]["110.0"] < d["prob_above"]["100.0"]
