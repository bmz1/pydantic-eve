from __future__ import annotations

from pathlib import Path

import pytest
from pydantic_ai import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.capabilities import Capability, Hooks
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from pydantic_eve import OpenRouterModel, inspect_agent, load_agent, normalize_model, openrouter
from pydantic_eve.cli import main as cli_main


def test_normalize_model() -> None:
    assert normalize_model("anthropic/claude-sonnet-4-6") == "anthropic:claude-sonnet-4-6"
    assert normalize_model("openai/gpt-5") == "openai:gpt-5"
    assert normalize_model("google/gemini-2.5-pro") == "google-gla:gemini-2.5-pro"
    assert normalize_model("openai:gpt-4o") == "openai:gpt-4o"
    assert normalize_model("openrouter/anthropic/claude-sonnet-4-6") == "openrouter:anthropic/claude-sonnet-4-6"
    assert normalize_model("openrouter:anthropic/claude-sonnet-4-6") == "openrouter:anthropic/claude-sonnet-4-6"
    assert normalize_model("anthropic/claude-sonnet-4-6", provider="openrouter") == "openrouter:anthropic/claude-sonnet-4-6"
    assert normalize_model("google-gla:gemini-2.5-pro", provider="openrouter") == "openrouter:google/gemini-2.5-pro"


def test_openrouter_provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-or-key")
    agent_dir = tmp_path / "agent"
    agent_dir.mkdir()
    (agent_dir / "agent.py").write_text(
        'from pydantic_eve import define_agent\nagent = define_agent(model="anthropic/claude-sonnet-4-6", provider="openrouter")\n',
        encoding="utf-8",
    )
    (agent_dir / "instructions.md").write_text("Be brief.", encoding="utf-8")

    manifest = inspect_agent(agent_dir)
    assert manifest.model == "openrouter:anthropic/claude-sonnet-4-6"

    agent = load_agent(agent_dir)
    assert isinstance(agent.model, OpenRouterModel)
    assert agent.model.model_name == "anthropic/claude-sonnet-4-6"

    explicit = openrouter("openai:gpt-4o", api_key="explicit-key", app_title="pydantic-eve")
    assert isinstance(explicit, OpenRouterModel)
    assert explicit.model_name == "openai/gpt-4o"


def test_minimal_instructions_only_agent(tmp_path: Path) -> None:
    agent_dir = tmp_path / "agent"
    agent_dir.mkdir()
    (agent_dir / "instructions.md").write_text("Always be brief.", encoding="utf-8")

    agent = load_agent(agent_dir, model=TestModel(custom_output_text="ok"))
    result = agent.run_sync("hello")
    assert result.output == "ok"


def test_tools_and_lib_imports(tmp_path: Path) -> None:
    agent_dir = tmp_path / "agent"
    (agent_dir / "lib").mkdir(parents=True)
    (agent_dir / "tools").mkdir()

    (agent_dir / "lib" / "math_utils.py").write_text(
        "def double(n: int) -> int:\n    return n * 2\n",
        encoding="utf-8",
    )
    (agent_dir / "tools" / "double_num.py").write_text(
        "from math_utils import double\n\n"
        "def double_num(n: int) -> int:\n"
        '    """Double an integer."""\n'
        "    return double(n)\n",
        encoding="utf-8",
    )

    agent = load_agent(agent_dir, model=TestModel(call_tools=["double_num"]))
    result = agent.run_sync("double something")
    assert '"double_num":0' in result.output or "double_num" in result.output


def test_first_class_capabilities(tmp_path: Path) -> None:
    agent_dir = tmp_path / "agent"
    (agent_dir / "capabilities").mkdir(parents=True)
    events: list[str] = []

    (agent_dir / "agent.py").write_text(
        "from pydantic_ai.capabilities import Capability\n"
        "from pydantic_eve import define_agent\n\n"
        "def ping() -> str:\n"
        '    """Return pong."""\n'
        '    return "pong"\n\n'
        'agent = define_agent(capabilities=[Capability(id="inline-cap", tools=[ping])])\n',
        encoding="utf-8",
    )
    (agent_dir / "capabilities" / "greeter.py").write_text(
        "from pydantic_ai.capabilities import Capability\n\n"
        "def greet(name: str) -> str:\n"
        '    """Greet a person."""\n'
        '    return f"hi {name}"\n\n'
        'capability = Capability(id="greeter", tools=[greet])\n',
        encoding="utf-8",
    )

    runtime_hooks = Hooks()

    @runtime_hooks.on.before_run
    async def _on_start(ctx):
        events.append("before_run")

    agent = load_agent(
        agent_dir,
        model=TestModel(call_tools=["ping", "greet"]),
        capabilities=[runtime_hooks],
    )
    result = agent.run_sync("run both capability tools")
    assert "pong" in result.output
    assert "hi a" in result.output
    assert events == ["before_run"]


def test_skills_packaged_flat_and_programmatic(tmp_path: Path) -> None:
    agent_dir = tmp_path / "agent"
    (agent_dir / "skills" / "pkg-skill").mkdir(parents=True)

    (agent_dir / "skills" / "pkg-skill" / "SKILL.md").write_text(
        "---\nname: pkg-skill\ndescription: Packaged skill.\n---\nPackaged body.\n",
        encoding="utf-8",
    )
    (agent_dir / "skills" / "flat_skill.md").write_text(
        "---\nname: flat-skill\ndescription: Flat markdown skill.\n---\nFlat body.\n",
        encoding="utf-8",
    )
    (agent_dir / "skills" / "code_skill.py").write_text(
        "from pydantic_eve import define_skill\n\n"
        'skill = define_skill(description="Programmatic skill.", content="Code body.")\n',
        encoding="utf-8",
    )

    manifest = inspect_agent(agent_dir)
    assert set(manifest.skills) == {"pkg-skill", "flat_skill", "code_skill"}

    seen_tools: list[str] = []

    def inspect_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen_tools.extend(t.name for t in info.function_tools)
        return ModelResponse(parts=[TextPart("done")])

    agent = load_agent(agent_dir, model=FunctionModel(inspect_model))
    result = agent.run_sync("check skills")
    assert result.output == "done"
    assert "load_capability" in seen_tools


def test_recursive_subagents_and_hooks(tmp_path: Path) -> None:
    agent_dir = tmp_path / "agent"
    sub_dir = agent_dir / "subagents" / "helper"
    (sub_dir / "tools").mkdir(parents=True)
    (agent_dir / "hooks").mkdir(parents=True)

    (agent_dir / "instructions.md").write_text("Delegate to helper.", encoding="utf-8")
    (sub_dir / "agent.py").write_text(
        'from pydantic_eve import define_agent\nagent = define_agent(description="A helper subagent.")\n',
        encoding="utf-8",
    )
    (sub_dir / "instructions.md").write_text("You are helper.", encoding="utf-8")
    (sub_dir / "tools" / "magic.py").write_text(
        'def magic() -> str:\n    """Return magic value."""\n    return "42"\n',
        encoding="utf-8",
    )
    (agent_dir / "hooks" / "tracker.py").write_text(
        "from pydantic_ai.capabilities import Hooks\n\n"
        "CALLED: list[str] = []\n"
        "hooks = Hooks()\n\n"
        "@hooks.on.before_tool_execute\n"
        "async def _track(ctx, *, call, tool_def, args):\n"
        "    CALLED.append(tool_def.name)\n"
        "    return args\n",
        encoding="utf-8",
    )

    step = 0

    def delegating_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        nonlocal step
        tool_names = {t.name for t in info.function_tools}
        if "delegate_task" in tool_names and step == 0:
            step += 1
            return ModelResponse(
                parts=[ToolCallPart("delegate_task", {"agent_name": "helper", "task": "compute magic"})]
            )
        if "magic" in tool_names:
            return ModelResponse(parts=[TextPart("subagent-answer-42")])
        return ModelResponse(parts=[TextPart("parent-done")])

    agent = load_agent(agent_dir, model=FunctionModel(delegating_model))
    result = agent.run_sync("delegate please")
    assert result.output == "parent-done"
    assert step == 1


def test_showcase_agent_loads_and_runs() -> None:
    repo_agent = Path(__file__).resolve().parent.parent / "agent"
    manifest = inspect_agent(repo_agent)
    assert manifest.name == "travel-assistant"
    assert manifest.model == "anthropic:claude-sonnet-4-6"
    assert "current_time" in manifest.capabilities
    assert "get_weather" in manifest.tools
    assert "trip-planning" in manifest.skills
    assert "concise_summary" in manifest.skills
    assert "researcher" in manifest.subagents
    assert "audit" in manifest.hooks

    agent = load_agent(repo_agent, model=TestModel(call_tools=["get_weather"]))
    result = agent.run_sync("What is the weather?")
    assert "Sunny" in result.output


def test_cli_init_and_inspect(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / "my_agent"
    assert cli_main(["init", str(target)]) == 0
    assert (target / "agent.py").is_file()
    assert (target / "instructions.md").is_file()
    assert (target / "capabilities").is_dir()

    assert cli_main(["inspect", str(target)]) == 0
    out = capsys.readouterr().out
    assert "echo" in out
