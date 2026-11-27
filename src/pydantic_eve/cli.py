"""Command-line interface for pydantic-eve (`init`, `inspect`, `run`, `port`)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .loader import inspect_agent, load_agent
from .port import port_eve_project


def _cmd_init(args: argparse.Namespace) -> int:
    target = Path(args.path).resolve()
    (target / "tools").mkdir(parents=True, exist_ok=True)
    (target / "capabilities").mkdir(parents=True, exist_ok=True)
    (target / "skills").mkdir(parents=True, exist_ok=True)

    (target / "agent.py").write_text(
        'from pydantic_eve import define_agent\n\n'
        'agent = define_agent(\n'
        f'    model={args.model!r},\n'
        '    description="A helpful filesystem-first Pydantic AI agent.",\n'
        ')\n',
        encoding="utf-8",
    )
    (target / "instructions.md").write_text(
        "# Instructions\n\nYou are a concise, helpful assistant.\n",
        encoding="utf-8",
    )
    (target / "tools" / "echo.py").write_text(
        'def echo(text: str) -> str:\n'
        '    """Echo back the given text."""\n'
        '    return text\n',
        encoding="utf-8",
    )
    print(f"Initialized pydantic-eve agent at {target}")
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    m = inspect_agent(args.path)
    print(f"Agent:        {m.name} ({m.root})")
    print(f"Model:        {m.model or '(default)'}")
    if m.description:
        print(f"Description:  {m.description}")
    print(f"Instructions: {', '.join(p.name for p in m.instructions_files) or '(none)'}")
    print(f"Capabilities: {', '.join(m.capabilities) or '(none)'}")
    print(f"Tools:        {', '.join(m.tools) or '(none)'}")
    print(f"Skills:       {', '.join(m.skills) or '(none)'}")
    print(f"Subagents:    {', '.join(m.subagents) or '(none)'}")
    print(f"Connections:  {', '.join(m.connections) or '(none)'}")
    print(f"Hooks:        {', '.join(m.hooks) or '(none)'}")
    print(f"Workspace:    {m.workspace or '(none)'}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    provider = "openrouter" if args.openrouter else args.provider
    agent = load_agent(args.agent, model=args.model, provider=provider)
    result = agent.run_sync(args.prompt)
    print(result.output)
    return 0


def _cmd_port(args: argparse.Namespace) -> int:
    report = port_eve_project(args.source, args.destination)
    print(f"Ported {report.source} -> {report.destination}")
    print(f"  Copied:    {len(report.copied)} file(s)")
    print(f"  Generated: {len(report.generated)} file(s)")
    if report.todos:
        print("  Needs logic port:")
        for p in report.todos:
            print(f"    - {p.relative_to(report.destination)}")
    if report.skipped:
        print("  Skipped:")
        for item in report.skipped:
            print(f"    - {item}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pydantic-eve",
        description="Filesystem-first agents (eve.dev layout) on Pydantic AI & Pydantic AI Harness.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Scaffold a new pydantic-eve agent directory.")
    p_init.add_argument("path", nargs="?", default="agent", help="Target directory (default: agent)")
    p_init.add_argument("--model", default="openai:gpt-4o", help="Model identifier")
    p_init.set_defaults(func=_cmd_init)

    p_inspect = sub.add_parser("inspect", help="Inspect an agent directory without calling an LLM.")
    p_inspect.add_argument("path", nargs="?", default="agent", help="Agent directory (default: agent)")
    p_inspect.set_defaults(func=_cmd_inspect)

    p_run = sub.add_parser("run", help="Run a prompt against an agent directory.")
    p_run.add_argument("prompt", help="User prompt to send to the agent")
    p_run.add_argument("--agent", default="agent", help="Agent directory (default: agent)")
    p_run.add_argument("--model", default=None, help="Override model identifier (e.g. openrouter:anthropic/claude-sonnet-4-6)")
    p_run.add_argument("--provider", default=None, help="Route model through a provider (e.g. openrouter)")
    p_run.add_argument("--openrouter", action="store_true", help="Shorthand for --provider openrouter (uses OPENROUTER_API_KEY)")
    p_run.set_defaults(func=_cmd_run)

    p_port = sub.add_parser("port", help="Port a TypeScript eve.dev project to Python pydantic-eve.")
    p_port.add_argument("source", help="Path to eve.dev project root or agent/ directory")
    p_port.add_argument("destination", help="Output directory for the Python agent")
    p_port.set_defaults(func=_cmd_port)

    parsed = parser.parse_args(argv)
    return parsed.func(parsed)


if __name__ == "__main__":
    sys.exit(main())
