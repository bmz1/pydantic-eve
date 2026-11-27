"""End-to-end demo of pydantic-eve:
1. Loading & running the filesystem-first `agent/` with first-class capabilities.
2. Porting a TypeScript `eve.dev` project (`examples/ts_eve_sample`) to Python.

Run with:
    .venv/bin/python examples/demo.py
    .venv/bin/python examples/demo.py --live   # uses real model from agent/agent.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from pydantic_ai.capabilities import Hooks
from pydantic_ai.models.test import TestModel

from pydantic_eve import inspect_agent, load_agent, port_eve_project

ROOT = Path(__file__).resolve().parent.parent


def demo_load_and_run(*, live: bool) -> None:
    print("=== 1. Inspect & Run ./agent ===")
    manifest = inspect_agent(ROOT / "agent")
    print(f"Name:         {manifest.name}")
    print(f"Model:        {manifest.model}")
    print(f"Capabilities: {manifest.capabilities}")
    print(f"Tools:        {manifest.tools}")
    print(f"Skills:       {manifest.skills}")
    print(f"Subagents:    {manifest.subagents}")
    print(f"Hooks:        {manifest.hooks}")

    # Compose an extra first-class capability at runtime
    trace = Hooks()

    @trace.on.before_tool_execute
    async def _log_tool(ctx, *, call, tool_def, args):
        print(f"  [hook] calling tool `{tool_def.name}` with {args}")
        return args

    model = None if live else TestModel(call_tools=["get_weather"])
    agent = load_agent(ROOT / "agent", model=model, capabilities=[trace])
    result = agent.run_sync("What is the weather in Tokyo?")
    print(f"Output:       {result.output}\n")


def demo_port_from_ts() -> None:
    print("=== 2. Port TypeScript eve.dev -> Python pydantic-eve ===")
    ts_sample = ROOT / "examples" / "ts_eve_sample"
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp) / "ported_agent"
        report = port_eve_project(ts_sample, out_dir)
        print(f"Copied:    {len(report.copied)} file(s)")
        print(f"Generated: {len(report.generated)} file(s)")
        print("\n--- Generated agent.py ---")
        print((out_dir / "agent.py").read_text(encoding="utf-8").strip())
        print("\n--- Generated tools/get_weather.py ---")
        print((out_dir / "tools" / "get_weather.py").read_text(encoding="utf-8").strip())

        ported = load_agent(out_dir, model=TestModel(call_tools=[], custom_output_text="Ported agent ready!"))
        print(f"\nLoaded ported agent `{ported.name}` -> {ported.run_sync('hi').output}")


if __name__ == "__main__":
    demo_load_and_run(live="--live" in sys.argv)
    demo_port_from_ts()
