from __future__ import annotations

from pathlib import Path

from pydantic_ai.models.test import TestModel

from pydantic_eve import inspect_agent, load_agent, port_eve_project
from pydantic_eve.cli import main as cli_main


def _create_mock_ts_eve_project(root: Path) -> Path:
    agent = root / "agent"
    (agent / "tools").mkdir(parents=True)
    (agent / "skills" / "code-review").mkdir(parents=True)
    (agent / "connections").mkdir()
    (agent / "hooks").mkdir()
    (agent / "subagents" / "reviewer").mkdir(parents=True)
    (agent / "workspace").mkdir()
    (agent / "channels").mkdir()

    (agent / "agent.ts").write_text(
        'import { defineAgent } from "eve";\n'
        "export default defineAgent({\n"
        '  model: "anthropic/claude-sonnet-4-6",\n'
        '  reasoning: "high",\n'
        '  description: "Ported TS agent",\n'
        "});\n",
        encoding="utf-8",
    )
    (agent / "instructions.md").write_text("# Core Instructions\nBe accurate.\n", encoding="utf-8")
    (agent / "tools" / "get-weather.ts").write_text(
        'import { defineTool } from "eve/tools";\n'
        'import { z } from "zod";\n'
        "export default defineTool({\n"
        '  description: "Get weather for a city.",\n'
        "  inputSchema: z.object({\n"
        "    city: z.string(),\n"
        "    days: z.number().int().optional(),\n"
        "  }),\n"
        "  async execute({ city, days }) {\n"
        '    return { city, days: days ?? 1, condition: "Sunny" };\n'
        "  },\n"
        "});\n",
        encoding="utf-8",
    )
    (agent / "skills" / "code-review" / "SKILL.md").write_text(
        "---\nname: code-review\ndescription: Review diffs carefully.\n---\nCheck edge cases.\n",
        encoding="utf-8",
    )
    (agent / "skills" / "quick.md").write_text(
        "---\nname: quick\ndescription: Quick checklist.\n---\nKeep it short.\n",
        encoding="utf-8",
    )
    (agent / "skills" / "dynamic.ts").write_text(
        'import { defineSkill } from "eve/skills";\n'
        "export default defineSkill({\n"
        '  description: "Dynamic TS skill",\n'
        '  content: "Follow dynamic steps.",\n'
        "});\n",
        encoding="utf-8",
    )
    (agent / "connections" / "docs.ts").write_text(
        'import { defineMcpClientConnection } from "eve/connections";\n'
        "export default defineMcpClientConnection({\n"
        '  url: "https://docs.example.com/mcp",\n'
        "});\n",
        encoding="utf-8",
    )
    (agent / "hooks" / "audit.ts").write_text(
        'import { defineHook } from "eve/hooks";\n'
        "export default defineHook({ on: ['turn.settled'], async execute() {} });\n",
        encoding="utf-8",
    )
    (agent / "subagents" / "reviewer" / "agent.ts").write_text(
        'import { defineAgent } from "eve";\n'
        'export default defineAgent({ description: "Reviews code." });\n',
        encoding="utf-8",
    )
    (agent / "subagents" / "reviewer" / "instructions.md").write_text(
        "You review code.\n",
        encoding="utf-8",
    )
    (agent / "workspace" / "hello.txt").write_text("seed file\n", encoding="utf-8")
    (agent / "channels" / "slack.ts").write_text("export default {};\n", encoding="utf-8")
    return root


def test_port_eve_project_end_to_end(tmp_path: Path) -> None:
    ts_root = _create_mock_ts_eve_project(tmp_path / "ts-eve")
    py_out = tmp_path / "py-agent"

    report = port_eve_project(ts_root, py_out)

    assert (py_out / "agent.py").is_file()
    assert (py_out / "instructions.md").is_file()
    assert (py_out / "tools" / "get_weather.py").is_file()
    assert (py_out / "skills" / "code-review" / "SKILL.md").is_file()
    assert (py_out / "skills" / "quick.md").is_file()
    assert (py_out / "skills" / "dynamic.py").is_file()
    assert (py_out / "connections" / "docs.py").is_file()
    assert (py_out / "hooks" / "audit.py").is_file()
    assert (py_out / "subagents" / "reviewer" / "agent.py").is_file()
    assert (py_out / "workspace" / "hello.txt").is_file()
    assert any("channels/" in s for s in report.skipped)

    tool_src = (py_out / "tools" / "get_weather.py").read_text(encoding="utf-8")
    assert "async def get_weather(city: str, days: int | None = None)" in tool_src

    manifest = inspect_agent(py_out)
    assert manifest.model == "anthropic:claude-sonnet-4-6"
    assert "get_weather" in manifest.tools
    assert "reviewer" in manifest.subagents
    assert "docs" in manifest.connections
    assert "audit" in manifest.hooks
    assert manifest.workspace == (py_out / "workspace").resolve()

    # Remove the placeholder MCP connection before offline TestModel run
    (py_out / "connections" / "docs.py").unlink()
    agent = load_agent(py_out, model=TestModel(call_tools=[], custom_output_text="ported-ok"))
    result = agent.run_sync("hi")
    assert result.output == "ported-ok"


def test_cli_port(tmp_path: Path) -> None:
    ts_root = _create_mock_ts_eve_project(tmp_path / "ts-eve-cli")
    py_out = tmp_path / "py-out-cli"
    assert cli_main(["port", str(ts_root), str(py_out)]) == 0
    assert (py_out / "agent.py").is_file()
