"""Command-line entry point.

  python -m commodity_agent setup [--unrestricted]       create/update the agent (once)
  python -m commodity_agent analyze gold --horizon 30    full report with forecast + trade idea
  python -m commodity_agent analyze wti brent --chat     report, then ask follow-ups
  python -m commodity_agent chat                         open-ended Q&A with the strategist
  python -m commodity_agent score                        how have past forecasts done?
  python -m commodity_agent tool get_market_snapshot '{"instrument": "gold"}'   run a tool locally
"""

from __future__ import annotations

import argparse
import json
import sys

from . import config


def _load_dotenv() -> None:
    env = config.PROJECT_ROOT / ".env"
    if not env.exists():
        return
    import os
    for line in env.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main(argv: list[str] | None = None) -> int:
    _load_dotenv()
    p = argparse.ArgumentParser(prog="commodity_agent", description="Oil & gold research and trading agent")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("setup", help="create or update the Managed Agents environment and agent")
    s.add_argument("--unrestricted", action="store_true",
                   help="give the agent's sandbox and web tools full internet egress instead of the "
                        "curated news-domain allowlist")

    a = sub.add_parser("analyze", help="full research report with forecast and trade idea")
    a.add_argument("instruments", nargs="+", help=f"e.g. gold, wti, brent ({', '.join(config.INSTRUMENTS)})")
    a.add_argument("--horizon", type=int, default=30, help="forecast horizon in calendar days (default 30)")
    a.add_argument("--question", help="a specific question the report must answer")
    a.add_argument("--budget", type=float, default=config.DEFAULT_SESSION_BUDGET_USD,
                   help=f"hard spend cap for the session in USD (default {config.DEFAULT_SESSION_BUDGET_USD:g})")
    a.add_argument("--no-outcome", action="store_true",
                   help="skip the rubric-graded revision loop (cheaper, faster, less checked)")
    a.add_argument("--max-iterations", type=int, default=3, help="max grader iterations (default 3)")
    a.add_argument("--chat", action="store_true", help="stay in the session for follow-up questions")

    c = sub.add_parser("chat", help="interactive Q&A with the strategist")
    c.add_argument("--budget", type=float, default=config.DEFAULT_SESSION_BUDGET_USD)

    sc = sub.add_parser("score", help="score past forecasts against realized prices")
    sc.add_argument("instrument", nargs="?")

    t = sub.add_parser("tool", help="run one data tool locally (no Claude call, no cost)")
    t.add_argument("name", nargs="?", help="tool name; omit to list tools")
    t.add_argument("json_args", nargs="?", default="{}", help="JSON object of arguments")

    args = p.parse_args(argv)
    try:
        return _dispatch(p, args)
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001 - turn SDK failures into readable messages
        import anthropic
        if isinstance(exc, anthropic.AuthenticationError) or "authentication method" in str(exc):
            print("No valid Anthropic credentials. Put ANTHROPIC_API_KEY in commodity-agent/.env "
                  "(see .env.example) or run `ant auth login`.", file=sys.stderr)
            return 2
        if isinstance(exc, anthropic.APIStatusError):
            print(f"Anthropic API error {exc.status_code}: {exc.message}", file=sys.stderr)
            return 1
        raise


def _dispatch(p: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    if args.cmd == "setup":
        from .provision import setup
        setup(unrestricted=args.unrestricted)
    elif args.cmd == "analyze":
        bad = [i for i in args.instruments if not config.resolve_instrument(i)]
        if bad:
            p.error(f"unknown instrument(s) {bad}; choose from {list(config.INSTRUMENTS)}")
        from .runner import analyze
        analyze(args.instruments, args.horizon, args.question, args.budget,
                use_outcome=not args.no_outcome, max_iterations=args.max_iterations, chat=args.chat)
    elif args.cmd == "chat":
        from .runner import chat
        chat(args.budget)
    elif args.cmd == "score":
        from .tools.journal import get_forecast_track_record
        print(json.dumps(get_forecast_track_record(args.instrument), indent=2, default=str))
    elif args.cmd == "tool":
        from .tools import BY_NAME, run_tool
        if not args.name:
            for name, tool in BY_NAME.items():
                print(f"{name}\n    {tool.description[:150]}…\n")
            return 0
        text, is_error = run_tool(args.name, json.loads(args.json_args))
        if is_error:
            print(text, file=sys.stderr)
            return 1
        print(json.dumps(json.loads(text), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
