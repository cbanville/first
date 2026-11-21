import json

import numpy as np
import pandas as pd
import pytest

from commodity_agent import config
from commodity_agent.tools import journal, technicals


def _ohlc(n=400, drift=0.0005, vol=0.02, seed=1):
    rng = np.random.default_rng(seed)
    close = 70 * np.exp(np.cumsum(rng.normal(drift, vol, n)))
    idx = pd.bdate_range("2024-01-01", periods=n)
    high = close * (1 + np.abs(rng.normal(0, 0.005, n)))
    low = close * (1 - np.abs(rng.normal(0, 0.005, n)))
    return pd.DataFrame({"Open": close, "High": high, "Low": low, "Close": close, "Volume": 1000}, index=idx)


def test_rsi_bounds_and_extremes():
    up = pd.Series(np.linspace(1, 100, 100))
    assert technicals.rsi(up).iloc[-1] == pytest.approx(100.0)
    r = technicals.rsi(_ohlc()["Close"]).dropna()
    assert ((r >= 0) & (r <= 100)).all()


def test_realized_vol_recovers_input_vol():
    df = _ohlc(n=2000, drift=0.0, vol=0.015, seed=3)
    rv = technicals.realized_vol(df["Close"], 1500)
    assert rv == pytest.approx(0.015 * np.sqrt(252), rel=0.06)


def test_summary_shape_and_regimes():
    s = technicals.summarize(_ohlc(drift=0.002, vol=0.01))
    assert s["regime"].startswith("uptrend")
    assert s["systematic_signals"]["trend_ma"] == 1.0
    assert -1 <= s["systematic_signals"]["trend_composite"] <= 1
    down = technicals.summarize(_ohlc(drift=-0.002, vol=0.01))
    assert down["regime"].startswith("downtrend")
    assert all(x > s["last_close"] for x in s["swing_levels"]["resistance"])
    assert all(x < s["last_close"] for x in s["swing_levels"]["support"])


@pytest.fixture
def tmp_journal(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "JOURNAL_FILE", tmp_path / "forecasts.jsonl")
    return tmp_path / "forecasts.jsonl"


def _forecast(**over):
    f = {
        "instrument": "gold", "horizon_days": 30, "spot_at_forecast": 2650.0, "bias": "bullish",
        "confidence": 0.6, "invalidation_price": 2550.0, "summary": "test",
        "scenarios": [
            {"name": "bull", "probability": 0.35, "price_low": 2750, "price_high": 2900, "trigger": "x"},
            {"name": "base", "probability": 0.45, "price_low": 2600, "price_high": 2750, "trigger": "y"},
            {"name": "bear", "probability": 0.20, "price_low": 2450, "price_high": 2600, "trigger": "z"},
        ],
    }
    f.update(over)
    return f


def test_record_and_replace_within_session(tmp_journal):
    r1 = journal.record_forecast(_forecast(), session_id="sesn_1")
    r2 = journal.record_forecast(_forecast(confidence=0.55), session_id="sesn_1")
    assert r2["replaced_previous"] and r1["forecast_id"] == r2["forecast_id"]
    journal.record_forecast(_forecast(), session_id="sesn_2")
    rows = [json.loads(x) for x in tmp_journal.read_text().splitlines()]
    assert len(rows) == 2
    assert rows[0]["confidence"] == 0.55


def test_probabilities_must_sum_to_one(tmp_journal):
    bad = _forecast()
    bad["scenarios"][0]["probability"] = 0.6
    with pytest.raises(ValueError, match="sum to 1"):
        journal.record_forecast(bad)


def test_scoring():
    f = _forecast()
    hit = journal.score_forecast(f, 2700.0)
    assert hit["direction_hit"] and hit["realized_scenario"] == "base" and hit["inside_base_range"]
    assert hit["brier_score"] == pytest.approx(0.35 ** 2 + 0.55 ** 2 + 0.20 ** 2)
    miss = journal.score_forecast(f, 2400.0)  # below every range -> nearest is bear
    assert not miss["direction_hit"] and miss["realized_scenario"] == "bear" and not miss["inside_any_range"]
    assert miss["invalidation_breached_at_target"] is True
