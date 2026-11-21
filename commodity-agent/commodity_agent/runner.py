"""Drive a Managed Agents session: stream events, run custom tools locally, save outputs."""

from __future__ import annotations

import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import anthropic
import httpx2  # the Anthropic SDK's HTTP client

from . import config
from .prompts import REPORT_RUBRIC, analysis_task
from .provision import require_state
from .tools import run_tool

_MANAGED_AGENTS_BETA = "managed-agents-2026-04-01"
_RECONNECT_ERRORS = (anthropic.APIConnectionError, httpx2.TransportError, httpx2.StreamError)


def _short(obj, limit: int = 110) -> str:
    text = str(obj).replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _dollars(amount) -> str:
    try:
        return f"${int(amount.amount) / 100:.2f}"
    except (AttributeError, TypeError, ValueError):
        return "n/a"


class SessionDriver:
    """Runs one session turn at a time. Custom tool calls execute in a small thread pool so
    parallel calls from the agent run concurrently; each result is sent back as it finishes."""

    def __init__(self, client: anthropic.Anthropic, session_id: str, interactive: bool):
        self.client = client
        self.session_id = session_id
        self.interactive = interactive
        self.seen: set[str] = set()
        self.answered_tools: set[str] = set()
        self.pool = ThreadPoolExecutor(max_workers=6)
        self.print_lock = threading.Lock()
        self.turn_text: list[str] = []
        self.last_stop_reason: str | None = None

    # -- output ------------------------------------------------------------
    def say(self, msg: str = "", end: str = "\n") -> None:
        with self.print_lock:
            print(msg, end=end, flush=True)

    # -- sending -----------------------------------------------------------
    def send(self, events: list[dict]) -> list[str]:
        resp = self.client.beta.sessions.events.send(session_id=self.session_id, events=events)
        return [e.id for e in (resp.data or [])]

    def _run_custom_tool(self, event) -> None:
        started = time.time()
        text, is_error = run_tool(event.name, dict(event.input or {}), session_id=self.session_id)
        payload = {
            "type": "user.custom_tool_result",
            "custom_tool_use_id": event.id,
            "content": [{"type": "text", "text": text}],
            "is_error": is_error,
        }
        for attempt in range(4):
            try:
                self.send([payload])
                break
            except _RECONNECT_ERRORS + (anthropic.InternalServerError,):
                time.sleep(2 ** attempt)
        else:
            self.say(f"  ! could not deliver result for {event.name}; the session will wait for it")
            return
        status = "error" if is_error else "ok"
        self.say(f"  ← {event.name} {status} ({time.time() - started:.1f}s)"
                 + (f": {_short(text)}" if is_error else ""))

    def _confirm(self, event) -> None:
        """A built-in tool call the server could not auto-approve. Ask the human if one is
        present; otherwise deny (never blanket-approve unattended)."""
        allow = False
        if self.interactive:
            with self.print_lock:
                answer = input(f"\n  ? Agent wants to run {event.name}: {_short(event.input, 300)}\n"
                               f"    Allow? [y/N] ").strip().lower()
            allow = answer in ("y", "yes")
        confirmation = {"type": "user.tool_confirmation", "tool_use_id": event.id,
                        "result": "allow" if allow else "deny"}
        if not allow:
            confirmation["deny_message"] = "Not approved by the operator. Continue without this call."
        self.send([confirmation])

    # -- event handling ----------------------------------------------------
    def handle(self, event) -> bool:
        """Process one event. Returns True when the current turn is over."""
        etype = event.type
        if event.id not in self.seen:
            self.seen.add(event.id)
            self._render(event)
        if etype == "session.status_terminated":
            self.last_stop_reason = "terminated"
            return True
        if etype == "session.status_idle":
            reason = getattr(event.stop_reason, "type", None)
            if reason == "requires_action":
                return False
            self.last_stop_reason = reason
            return True
        return False

    def _render(self, event) -> None:
        etype = event.type
        if etype == "agent.message":
            for block in event.content or []:
                if getattr(block, "type", None) == "text":
                    self.turn_text.append(block.text)
                    self.say(block.text, end="")
            self.say()
        elif etype == "agent.custom_tool_use":
            if event.id not in self.answered_tools:
                self.answered_tools.add(event.id)
                self.say(f"  → {event.name}({_short(event.input, 90)})")
                self.pool.submit(self._run_custom_tool, event)
        elif etype == "agent.tool_use":
            inp = event.input or {}
            detail = inp.get("query") or inp.get("url") or inp.get("command") or inp.get("file_path") or inp
            self.say(f"  · {event.name}: {_short(detail, 100)}")
            if getattr(event, "evaluated_permission", None) == "ask":
                self._confirm(event)
        elif etype == "span.outcome_evaluation_end":
            self.say(f"\n  ✓ grader (iteration {event.iteration}): {event.result} — {_short(event.explanation, 400)}\n")
        elif etype == "span.outcome_evaluation_start":
            self.say("\n  … grader is checking the report against the rubric")
        elif etype == "session.error":
            self.say(f"  ! session error: {_short(getattr(event, 'error', event), 300)}")
        elif etype == "agent.thread_context_compacted":
            self.say("  (context compacted)")
        elif etype == "session.status_rescheduled":
            self.say("  (session rescheduled after a retryable error)")

    # -- turn loop ---------------------------------------------------------
    def run_turn(self, kickoff: list[dict]) -> str | None:
        """Open the stream first, send the kickoff, and drive the session until the turn ends.
        Reconnects on dropped streams by replaying history (the SSE stream has no replay)."""
        self.turn_text = []
        kickoff_ids: list[str] | None = None
        failures = 0
        interrupted = False
        while True:
            try:
                with self.client.beta.sessions.events.stream(session_id=self.session_id) as stream:
                    if kickoff_ids is None:
                        kickoff_ids = self.send(kickoff)
                    elif self._catch_up(kickoff_ids):
                        return self.last_stop_reason
                    for event in stream:
                        if self.handle(event):
                            return self.last_stop_reason
                # Stream closed without a terminal event: loop and reconnect.
            except KeyboardInterrupt:
                if interrupted:
                    raise
                interrupted = True
                self.say("\n  Interrupting the agent (Ctrl+C again to quit immediately)…")
                self.send([{"type": "user.interrupt"}])
            except _RECONNECT_ERRORS as exc:
                failures += 1
                if failures > 6:
                    raise
                self.say(f"  (stream dropped: {type(exc).__name__}; reconnecting)")
                time.sleep(min(30, 2 ** failures))

    def _catch_up(self, kickoff_ids: list[str]) -> bool:
        """After a reconnect, process events missed while disconnected. Only events after
        this turn's kickoff decide whether the turn is over."""
        after_kickoff = False
        resolved = set()
        events = list(self.client.beta.sessions.events.list(session_id=self.session_id))
        for ev in events:
            if ev.type == "user.custom_tool_result":
                resolved.add(ev.custom_tool_use_id)
        done = False
        for ev in events:
            if ev.id in kickoff_ids:
                after_kickoff = True
                continue
            if not after_kickoff:
                self.seen.add(ev.id)
                continue
            if ev.type == "agent.custom_tool_use" and ev.id in resolved:
                self.answered_tools.add(ev.id)  # already answered before the drop; don't re-run
            turn_over = self.handle(ev)
            if ev.type.startswith("session.status"):
                done = turn_over  # the most recent status event decides
        return done


def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic()


def _console_link(session_id: str) -> str:
    workspace = os.environ.get("ANTHROPIC_WORKSPACE_ID", "default")
    return f"https://platform.claude.com/workspaces/{workspace}/sessions/{session_id}"


def create_session(client: anthropic.Anthropic, title: str, budget_usd: float):
    state = require_state()
    session = client.beta.sessions.create(
        agent={"type": "agent", "id": state["agent_id"], "version": state["agent_version"]},
        environment_id=state["environment_id"],
        title=title,
        budget={"type": "limit", "max_list_cost": {"amount": str(max(1, round(budget_usd * 100))), "currency": "USD"}},
        metadata={"app": "commodity-agent"},
    )
    print(f"Session {session.id}  (budget ${budget_usd:.2f})")
    print(f"Watch live: {_console_link(session.id)}\n")
    return session


def download_outputs(client: anthropic.Anthropic, session_id: str, dest: Path) -> list[Path]:
    """Fetch files the agent wrote to /mnt/session/outputs/. Indexing lags idle by ~1-3s."""
    saved: list[Path] = []
    for _ in range(5):
        files = list(client.beta.files.list(scope_id=session_id, betas=[_MANAGED_AGENTS_BETA]))
        if files:
            dest.mkdir(parents=True, exist_ok=True)
            for f in files:
                target = dest / Path(f.filename).name
                client.beta.files.download(f.id).write_to_file(target)
                saved.append(target)
            break
        time.sleep(2)
    return saved


def print_usage(client: anthropic.Anthropic, session_id: str) -> None:
    try:
        u = client.beta.sessions.retrieve(session_id=session_id).usage
    except anthropic.APIError:
        return
    print(f"\nUsage: input {u.input_tokens or 0:,} (+{u.cache_read_input_tokens or 0:,} cached) / "
          f"output {u.output_tokens or 0:,} tokens; list cost {_dollars(u.list_cost)}")


def _chat_loop(driver: SessionDriver) -> None:
    print("\nAsk follow-up questions (empty line or Ctrl+D to exit).")
    while True:
        try:
            q = input("\nyou> ").strip()
        except EOFError:
            break
        if not q:
            break
        print()
        reason = driver.run_turn([{"type": "user.message", "content": [{"type": "text", "text": q}]}])
        if reason in ("budget_reached", "terminated", "retries_exhausted"):
            print(f"\nSession stopped ({reason}).")
            break


def analyze(instruments: list[str], horizon_days: int, question: str | None, budget_usd: float,
            use_outcome: bool, max_iterations: int, chat: bool) -> None:
    client = _client()
    names = [config.resolve_instrument(i).name if config.resolve_instrument(i) else i for i in instruments]
    title = f"{' + '.join(names)} — {horizon_days}d outlook — {datetime.now():%Y-%m-%d}"
    session = create_session(client, title, budget_usd)
    driver = SessionDriver(client, session.id, interactive=sys.stdin.isatty())

    task = analysis_task(names, horizon_days, question)
    if use_outcome:
        kickoff = [{"type": "user.define_outcome", "description": task,
                    "rubric": {"type": "text", "content": REPORT_RUBRIC}, "max_iterations": max_iterations}]
    else:
        kickoff = [{"type": "user.message", "content": [{"type": "text", "text": task}]}]

    reason = driver.run_turn(kickoff)
    if reason == "budget_reached":
        print(f"\nStopped at the ${budget_usd:.2f} session budget. Re-run with a higher --budget.")
    elif reason == "retries_exhausted":
        print("\nThe session failed after retries; see the Console link above for details.")

    slug = "_".join(i.lower() for i in instruments)
    dest = config.REPORTS_DIR / f"{datetime.now():%Y%m%d_%H%M}_{slug}"
    saved = download_outputs(client, session.id, dest)
    if not saved and driver.turn_text:
        dest.mkdir(parents=True, exist_ok=True)
        fallback = dest / "agent_output.md"
        fallback.write_text("".join(driver.turn_text))
        saved = [fallback]
    for p in saved:
        print(f"Saved {p}")
    print_usage(client, session.id)

    if chat and reason not in ("budget_reached", "terminated", "retries_exhausted"):
        _chat_loop(driver)
        print_usage(client, session.id)


def chat(budget_usd: float) -> None:
    client = _client()
    session = create_session(client, f"Commodity desk chat — {datetime.now():%Y-%m-%d %H:%M}", budget_usd)
    driver = SessionDriver(client, session.id, interactive=True)
    _chat_loop(driver)
    print_usage(client, session.id)
