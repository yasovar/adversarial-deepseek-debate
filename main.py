#!/usr/bin/env python3
from __future__ import annotations

import argparse
import dataclasses
import sys
import time
import webbrowser
from pathlib import Path
from typing import Sequence

from dashboard.state import DashboardState
from debate.config import Settings, load_dotenv
from debate.deepseek import DeepSeekClient
from debate.orchestrator import DebateHarness, RunResult


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Two isolated DeepSeek agents debate adversarially with server-side "
            "web search, then converge on a conclusion. A live local dashboard "
            "shows both public and private contexts."
        )
    )
    parser.add_argument("topic", help="Question or decision the agents must resolve.")
    parser.add_argument("--debate-turns", type=int, default=None)
    parser.add_argument("--consensus-turns", type=int, default=None)
    parser.add_argument("--model-a", default=None)
    parser.add_argument("--model-b", default=None)
    parser.add_argument(
        "--thinking-a",
        choices=("enabled", "disabled"),
        default=None,
        help="DeepSeek thinking mode for the Auditor.",
    )
    parser.add_argument(
        "--thinking-b",
        choices=("enabled", "disabled"),
        default=None,
        help="DeepSeek thinking mode for the Red Team agent.",
    )
    parser.add_argument(
        "--no-stream",
        action="store_true",
        help="Use non-streaming Chat Completions (dashboard updates per turn).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Artifact directory (default: runs/).",
    )
    parser.add_argument(
        "--execution",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "Enable the capped local Python sandbox and client-side web tools. "
            "Use --no-execution to force the server-side-only web-tool mode."
        ),
    )
    parser.add_argument(
        "--early-stop",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "Allow the debate to end when both agents signal readiness. "
            "Use --no-early-stop to force every configured debate turn."
        ),
    )
    parser.add_argument(
        "--no-dashboard",
        action="store_true",
        help="Do not start the local web dashboard.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Dashboard port. Default: choose a free localhost port.",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open the dashboard in the default browser once it starts.",
    )
    parser.add_argument(
        "--exit-after-run",
        action="store_true",
        help="Stop the dashboard and exit when the debate finishes.",
    )
    return parser


def _apply_overrides(
    settings: Settings, args: argparse.Namespace
) -> Settings:
    updates: dict[str, object] = {}
    if args.debate_turns is not None:
        updates["debate_turns"] = args.debate_turns
    if args.consensus_turns is not None:
        updates["consensus_turns"] = args.consensus_turns
    if args.model_a is not None:
        updates["model_a"] = args.model_a.strip()
    if args.model_b is not None:
        updates["model_b"] = args.model_b.strip()
    if args.thinking_a is not None:
        updates["thinking_a"] = args.thinking_a == "enabled"
    if args.thinking_b is not None:
        updates["thinking_b"] = args.thinking_b == "enabled"
    if args.no_stream:
        updates["stream"] = False
    if args.execution is not None:
        updates["execution_enabled"] = args.execution
    if args.early_stop is not None:
        updates["early_stop"] = args.early_stop
    if args.out is not None:
        updates["out_dir"] = args.out.expanduser().resolve()
    if updates:
        return dataclasses.replace(settings, **updates)
    return settings


def _print_result(result: RunResult) -> None:
    print("\n" + "=" * 72)
    if result.agreed:
        print("AGREED CONCLUSION")
        print("=" * 72)
        print(result.conclusion or "")
    else:
        print("NO AGREEMENT WITHIN THE CONSENSUS LIMIT")
        print("=" * 72)
        if result.final_proposal:
            print(f"Last proposal ({result.final_proposal_author}):")
            print(result.final_proposal)
    print()
    print(f"Debate turns:    {result.debate_turns}")
    print(f"Consensus turns: {result.consensus_turns}")
    print(
        "Tokens:          "
        f"prompt={result.usage.get('prompt_tokens', 0):,} "
        f"completion={result.usage.get('completion_tokens', 0):,} "
        f"reasoning={result.usage.get('reasoning_tokens', 0):,}"
    )
    print(
        "Tools:          "
        f"searches={result.usage.get('searches', 0)} "
        f"fetches={result.usage.get('fetches', 0)} "
        f"code_runs={result.usage.get('code_runs', 0)}"
    )
    print(f"Transcript:      {result.transcript_path}")
    print(f"Result JSON:     {result.result_path}")


def main(argv: Sequence[str] | None = None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)
    topic = args.topic.strip()
    if not topic:
        parser.error("topic must not be empty")
    if args.port is not None and not (0 <= args.port <= 65535):
        parser.error("--port must be between 0 and 65535")

    try:
        settings = Settings.from_env()
        settings = _apply_overrides(settings, args)
    except ValueError as exc:
        parser.error(str(exc))

    dashboard = DashboardState(enabled=not args.no_dashboard)
    client = DeepSeekClient(
        settings.api_key,
        base_url=settings.base_url,
        timeout=settings.http_timeout,
    )

    server = None
    if not args.no_dashboard:
        try:
            from dashboard.server import DashboardServer
        except ImportError as exc:
            print(
                "Dashboard dependencies are missing. Run:\n"
                "  python3 -m pip install -r requirements.txt",
                file=sys.stderr,
            )
            return 1
        server = DashboardServer(dashboard, port=args.port)
        try:
            url = server.start()
        except Exception as exc:
            print(f"Could not start dashboard: {exc}", file=sys.stderr)
            print(
                "Install the dashboard dependencies with:\n"
                "  python3 -m pip install -r requirements.txt",
                file=sys.stderr,
            )
            return 1
        print(f"Dashboard: {url}")
        if args.open:
            try:
                webbrowser.open(url)
            except Exception:
                pass

    exit_code = 0
    harness = DebateHarness(settings, topic, client, dashboard)
    try:
        result = harness.run()
        _print_result(result)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        exit_code = 130
    except Exception as exc:
        print(f"\nRun failed: {exc}", file=sys.stderr)
        exit_code = 1
    finally:
        if server is not None:
            if not args.exit_after_run:
                print(
                    f"\nDashboard still live at {server.url} — press Ctrl+C to stop."
                )
                try:
                    while True:
                        time.sleep(1)
                except KeyboardInterrupt:
                    pass
            server.stop()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
