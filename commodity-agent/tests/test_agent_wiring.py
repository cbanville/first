"""Checks on the agent definition and tool dispatch that need no network or API key."""

import json
from types import SimpleNamespace

from commodity_agent import config, provision
from commodity_agent.runner import SessionDriver
from commodity_agent.tools import BY_NAME, TOOLS, run_tool


def test_tool_specs_are_valid_custom_tools():
    names = set()
    for t in TOOLS:
        spec = t.spec()
        assert spec["type"] == "custom"
        assert not spec["name"].startswith(("mcp__", "ant__"))
        assert spec["name"] not in {"bash", "read", "write", "edit", "glob", "grep", "web_fetch", "web_search"}
        schema = spec["input_schema"]
        assert schema["type"] == "object"
        assert set(schema["required"]) <= set(schema["properties"])
        assert len(spec["description"]) > 40
        names.add(spec["name"])
    assert len(names) == len(TOOLS)


def test_agent_definition_shape():
    d = provision.agent_definition(unrestricted=False)
    assert d["model"] == {"id": config.MODEL, "effort": config.EFFORT}
    toolset = d["tools"][0]
    assert toolset["type"] == "agent_toolset_20260401"
    web = {c["name"]: c for c in toolset["configs"]}
    assert web["web_search"]["enabled"] and web["web_search"]["allowed_domains"] == config.NEWS_DOMAINS
    assert len(config.NEWS_DOMAINS) <= 64
    assert "allowed_domains" not in provision.agent_definition(unrestricted=True)["tools"][0]["configs"][0]
    env = provision._environment_config(False)["networking"]
    assert "reuters.com" in env["allowed_hosts"] and "*.reuters.com" in env["allowed_hosts"]


def test_run_tool_validates_arguments():
    text, err = run_tool("nope", {})
    assert err and "Unknown tool" in text
    text, err = run_tool("get_market_snapshot", {})
    assert err and "Missing required" in text
    text, err = run_tool("get_market_snapshot", {"instrument": "gold", "bogus": 1})
    assert err and "Unexpected" in text


def test_run_tool_option_strategy_end_to_end():
    text, err = run_tool("analyze_option_strategy", {
        "underlying_price": 70, "implied_vol": 0.3, "days_to_expiry": 30, "contract_multiplier": 1000,
        "legs": [{"kind": "put", "side": "long", "strike": 68}, {"kind": "put", "side": "short", "strike": 64}],
    })
    assert not err
    out = json.loads(text)
    assert out["net_premium_type"] == "debit" and isinstance(out["max_loss_total"], float)


def test_record_forecast_gets_session_id(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "JOURNAL_FILE", tmp_path / "f.jsonl")
    args = {
        "instrument": "wti", "horizon_days": 14, "spot_at_forecast": 70, "bias": "neutral",
        "confidence": 0.5, "invalidation_price": 65, "summary": "s",
        "scenarios": [{"name": n, "probability": p, "price_low": lo, "price_high": hi, "trigger": "t"}
                      for n, p, lo, hi in (("bull", .25, 74, 80), ("base", .5, 66, 74), ("bear", .25, 60, 66))],
    }
    text, err = run_tool("record_forecast", args, session_id="sesn_abc")
    assert not err, text
    row = json.loads((tmp_path / "f.jsonl").read_text())
    assert row["session_id"] == "sesn_abc" and row["instrument"] == "wti"


class _FakeEvents:
    def __init__(self):
        self.sent = []

    def send(self, session_id, events):
        self.sent.extend(events)
        return SimpleNamespace(data=[SimpleNamespace(id=f"sevt_sent_{len(self.sent)}")])


def _driver():
    events = _FakeEvents()
    client = SimpleNamespace(beta=SimpleNamespace(sessions=SimpleNamespace(events=events)))
    return SessionDriver(client, "sesn_test", interactive=False), events


def test_driver_idle_gate_and_custom_tool_roundtrip():
    d, events = _driver()
    tool_event = SimpleNamespace(id="sevt_1", type="agent.custom_tool_use", name="analyze_option_strategy",
                                 input={"underlying_price": 70, "implied_vol": 0.3, "days_to_expiry": 30,
                                        "legs": [{"kind": "call", "side": "long", "strike": 72}]})
    assert d.handle(tool_event) is False
    assert d.handle(tool_event) is False  # duplicate (e.g. replayed after reconnect) is ignored
    idle_wait = SimpleNamespace(id="sevt_2", type="session.status_idle", stop_reason=SimpleNamespace(type="requires_action"))
    assert d.handle(idle_wait) is False
    d.pool.shutdown(wait=True)
    assert len(events.sent) == 1
    sent = events.sent[0]
    assert sent["type"] == "user.custom_tool_result" and sent["custom_tool_use_id"] == "sevt_1"
    assert sent["is_error"] is False
    done = SimpleNamespace(id="sevt_3", type="session.status_idle", stop_reason=SimpleNamespace(type="end_turn"))
    assert d.handle(done) is True and d.last_stop_reason == "end_turn"


def test_driver_denies_unattended_confirmation():
    d, events = _driver()
    ev = SimpleNamespace(id="sevt_9", type="agent.tool_use", name="bash", input={"command": "rm -rf /"},
                         evaluated_permission="ask")
    d.handle(ev)
    assert events.sent == [{"type": "user.tool_confirmation", "tool_use_id": "sevt_9", "result": "deny",
                            "deny_message": "Not approved by the operator. Continue without this call."}]


def test_every_tool_is_registered():
    assert set(BY_NAME) == {t.name for t in TOOLS}


# --- Simulated session: custom tool call, dropped stream, reconnect via history -------------

import anthropic
import httpx2

from commodity_agent import runner


def _ev(id_, type_, **kw):
    return SimpleNamespace(id=id_, type=type_, **kw)


class _Stream:
    def __init__(self, events, drop_after=None):
        self.events, self.drop_after = events, drop_after

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        for i, e in enumerate(self.events):
            if i == self.drop_after:
                raise anthropic.APIConnectionError(request=httpx2.Request("GET", "https://api.anthropic.com"))
            yield e
        if self.drop_after is not None and self.drop_after >= len(self.events):
            raise anthropic.APIConnectionError(request=httpx2.Request("GET", "https://api.anthropic.com"))


class _SimEvents:
    """First stream: tool call + requires_action idle, then the connection drops. While
    'disconnected' the session finishes; the reconnect must recover it from history."""

    def __init__(self, tool_input):
        self.sent, self.streams = [], 0
        self.tool_event = _ev("sevt_tool", "agent.custom_tool_use", name="analyze_option_strategy", input=tool_input)
        self.history = []

    def send(self, session_id, events):
        self.sent.extend(events)
        ids = []
        for e in events:
            eid = "sevt_kick" if e["type"] in ("user.define_outcome", "user.message") else f"sevt_r{len(self.sent)}"
            ids.append(eid)
            self.history.append(_ev(eid, e["type"], custom_tool_use_id=e.get("custom_tool_use_id")))
        return SimpleNamespace(data=[SimpleNamespace(id=i) for i in ids])

    def stream(self, session_id):
        self.streams += 1
        if self.streams == 1:
            return _Stream([self.tool_event,
                            _ev("sevt_idle1", "session.status_idle", stop_reason=SimpleNamespace(type="requires_action"))],
                           drop_after=2)
        return _Stream([])  # history already contains the end of the turn

    def list(self, session_id):
        msg = _ev("sevt_msg", "agent.message", content=[SimpleNamespace(type="text", text="Report written.")])
        done = _ev("sevt_idle2", "session.status_idle", stop_reason=SimpleNamespace(type="end_turn"))
        hist = [h for h in self.history if h.id == "sevt_kick"] + [self.tool_event] + \
               [h for h in self.history if h.id != "sevt_kick"] + [msg, done]
        return iter(hist)


def test_run_turn_survives_dropped_stream(monkeypatch):
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)
    sim = _SimEvents({"underlying_price": 70, "implied_vol": 0.3, "days_to_expiry": 30,
                      "legs": [{"kind": "call", "side": "long", "strike": 72}]})
    client = SimpleNamespace(beta=SimpleNamespace(sessions=SimpleNamespace(events=sim)))
    d = runner.SessionDriver(client, "sesn_sim", interactive=False)
    reason = d.run_turn([{"type": "user.message", "content": [{"type": "text", "text": "go"}]}])
    d.pool.shutdown(wait=True)
    assert reason == "end_turn"
    assert sim.streams == 2  # reconnected once
    results = [e for e in sim.sent if e["type"] == "user.custom_tool_result"]
    assert len(results) == 1 and results[0]["custom_tool_use_id"] == "sevt_tool"  # ran exactly once
    assert "Report written." in "".join(d.turn_text)
