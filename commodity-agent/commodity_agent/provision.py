"""One-time setup: create (or update) the Managed Agents environment and agent.

The agent is a persisted, versioned object. Create it once, store its id in .agent_state.json,
and reuse it for every session. Re-running setup updates the agent in place (new version)
instead of creating a new one.
"""

from __future__ import annotations

import json

import anthropic

from . import config
from .prompts import SYSTEM_PROMPT
from .tools import TOOLS


def load_state() -> dict:
    if config.STATE_FILE.exists():
        return json.loads(config.STATE_FILE.read_text())
    return {}


def save_state(state: dict) -> None:
    config.STATE_FILE.write_text(json.dumps(state, indent=2) + "\n")


def _environment_config(unrestricted: bool) -> dict:
    if unrestricted:
        return {"type": "cloud", "networking": {"type": "unrestricted"}}
    hosts = sorted({h for d in config.NEWS_DOMAINS for h in (d, f"*.{d}")})
    return {
        "type": "cloud",
        "networking": {
            "type": "limited",
            "allowed_hosts": hosts,
            "allow_package_managers": True,  # lets the agent pip-install pandas etc. for ad-hoc analysis
            "allow_mcp_servers": False,
        },
    }


def agent_definition(unrestricted: bool) -> dict:
    web_limits = {} if unrestricted else {"allowed_domains": config.NEWS_DOMAINS}
    return {
        "name": config.AGENT_NAME,
        "description": "Researches crude oil and gold markets, forecasts probabilistic price scenarios, "
                       "and designs risk-defined futures/options trades.",
        "model": {"id": config.MODEL, "effort": config.EFFORT},
        "system": SYSTEM_PROMPT,
        "tools": [
            {
                "type": "agent_toolset_20260401",
                "default_config": {"enabled": True, "permission_policy": {"type": "auto"}},
                "configs": [
                    {"name": "web_search", "enabled": True, **web_limits},
                    {"name": "web_fetch", "enabled": True, "max_content_tokens": 30000, **web_limits},
                ],
            },
            *[t.spec() for t in TOOLS],
        ],
        "metadata": {"project": "commodity-agent"},
    }


def setup(unrestricted: bool = False) -> dict:
    client = anthropic.Anthropic()
    state = load_state()
    env_cfg = _environment_config(unrestricted)

    if state.get("networking") != ("unrestricted" if unrestricted else "limited") or not state.get("environment_id"):
        env = client.beta.environments.create(
            name=config.ENVIRONMENT_NAME + ("-open" if unrestricted else ""),
            config=env_cfg,
        )
        state["environment_id"] = env.id
        state["networking"] = "unrestricted" if unrestricted else "limited"
        save_state(state)  # persist now so a failed agent create doesn't orphan the environment
        print(f"Created environment {env.id} ({state['networking']} networking)")
    else:
        print(f"Reusing environment {state['environment_id']}")

    definition = agent_definition(unrestricted)
    if state.get("agent_id"):
        agent = client.beta.agents.update(agent_id=state["agent_id"], **definition)
        print(f"Updated agent {agent.id} -> version {agent.version}")
    else:
        agent = client.beta.agents.create(**definition)
        print(f"Created agent {agent.id} (version {agent.version})")
    state["agent_id"] = agent.id
    state["agent_version"] = agent.version
    save_state(state)
    print(f"Saved ids to {config.STATE_FILE}")
    return state


def require_state() -> dict:
    state = load_state()
    if not state.get("agent_id") or not state.get("environment_id"):
        raise SystemExit("No agent configured yet. Run:  python -m commodity_agent setup")
    return state
