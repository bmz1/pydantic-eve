"""Filesystem-first loader compiling an eve-style `agent/` directory into a Pydantic AI `Agent`."""

from __future__ import annotations

import hashlib
import importlib.util
import inspect
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml
from pydantic_ai import Agent
from pydantic_ai.capabilities import (
    AbstractCapability,
    AgentCapability,
    Capability,
    LocalWorkspace,
    Thinking,
)
from pydantic_ai.models import KnownModelName, Model
from pydantic_ai.tools import Tool
from pydantic_ai.toolsets import AbstractToolset
from pydantic_ai.workspaces import LocalWorkspaceBackend
from pydantic_ai_harness import Skills, SubAgent, SubAgents

from .config import DEFAULT_MODEL, AgentConfig, normalize_model


@dataclass(frozen=True)
class AgentManifest:
    """Structured summary of everything discovered inside an agent directory."""

    root: Path
    name: str
    model: str | None
    description: str | None
    instructions_files: list[Path] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    subagents: list[str] = field(default_factory=list)
    connections: list[str] = field(default_factory=list)
    hooks: list[str] = field(default_factory=list)
    workspace: Path | None = None


def _import_module(file_path: Path, agent_root: Path) -> ModuleType:
    """Import a Python module from `file_path` with `agent_root` and `agent_root/lib` importable."""
    resolved = file_path.resolve()
    digest = hashlib.sha1(str(resolved).encode()).hexdigest()[:10]
    module_name = f"_pydantic_eve_{resolved.stem}_{digest}"

    spec = importlib.util.spec_from_file_location(module_name, resolved)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load module from {resolved}")

    extra_paths = [str(agent_root.resolve())]
    lib_dir = (agent_root / "lib").resolve()
    if lib_dir.is_dir():
        extra_paths.append(str(lib_dir))

    added = [p for p in extra_paths if p not in sys.path]
    for p in added:
        sys.path.insert(0, p)
    try:
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        for p in added:
            if p in sys.path:
                sys.path.remove(p)


def _iter_python_files(directory: Path) -> list[Path]:
    """Return sorted public `.py` files in `directory` (excluding `_*.py`)."""
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.iterdir() if p.is_file() and p.suffix == ".py" and not p.name.startswith("_"))


def _parse_markdown_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Parse optional YAML frontmatter (`--- ... ---`) from a Markdown file."""
    stripped = text.lstrip()
    if not stripped.startswith("---"):
        return {}, text.strip()
    lines = stripped.splitlines()
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            raw_meta = "\n".join(lines[1:idx])
            body = "\n".join(lines[idx + 1 :]).strip()
            data = yaml.safe_load(raw_meta) or {}
            return (data if isinstance(data, dict) else {}), body
    return {}, text.strip()


def _load_agent_config(agent_dir: Path) -> tuple[AgentConfig, Agent[Any, Any] | None]:
    """Load `agent/agent.py` if present; supports `define_agent(...)` or a pre-built `Agent`."""
    agent_file = agent_dir / "agent.py"
    if not agent_file.is_file():
        return AgentConfig(), None

    mod = _import_module(agent_file, agent_dir)
    for attr in ("agent", "config", "default"):
        value = getattr(mod, attr, None)
        if isinstance(value, AgentConfig):
            return value, None
        if isinstance(value, Agent):
            return AgentConfig(), value

    for value in vars(mod).values():
        if isinstance(value, AgentConfig):
            return value, None
        if isinstance(value, Agent):
            return AgentConfig(), value

    raise ValueError(f"{agent_file} must define an `AgentConfig` via `define_agent(...)` (or an `Agent`).")


def _load_instructions(agent_dir: Path) -> list[str | Callable[..., Any]]:
    """Load static `instructions.md` and optional dynamic `instructions.py`."""
    parts: list[str | Callable[..., Any]] = []

    md_file = agent_dir / "instructions.md"
    if md_file.is_file():
        content = md_file.read_text(encoding="utf-8").strip()
        if content:
            parts.append(content)

    py_file = agent_dir / "instructions.py"
    if py_file.is_file():
        mod = _import_module(py_file, agent_dir)
        for attr in ("instructions", "get_instructions", "default"):
            val = getattr(mod, attr, None)
            if val is None:
                continue
            if isinstance(val, str):
                parts.append(val)
            elif callable(val):
                parts.append(val)
            elif isinstance(val, Sequence):
                parts.extend(val)
            break

    return parts


def _extract_capabilities_from_module(
    mod: ModuleType,
    preferred_names: Sequence[str],
    *,
    allow_callable: bool = False,
) -> list[AgentCapability[Any]]:
    """Extract one or more capabilities (`AbstractCapability` or `CapabilityFunc`) from a module."""
    found: list[AgentCapability[Any]] = []

    def _collect(obj: Any) -> bool:
        if isinstance(obj, AbstractCapability):
            found.append(obj)
            return True
        if allow_callable and callable(obj) and not isinstance(obj, type):
            found.append(obj)
            return True
        if isinstance(obj, (list, tuple)):
            matched = False
            for item in obj:
                if _collect(item):
                    matched = True
            return matched
        return False

    for name in preferred_names:
        val = getattr(mod, name, None)
        if val is not None and _collect(val):
            return found

    for attr_name, val in vars(mod).items():
        if attr_name.startswith("_"):
            continue
        if isinstance(val, AbstractCapability):
            found.append(val)
    return found


def _load_tools(agent_dir: Path) -> tuple[list[Tool[Any]], list[AbstractToolset[Any]]]:
    """Load tools from `agent/tools/*.py`. Filename stem becomes the default tool name."""
    tools: list[Tool[Any]] = []
    toolsets: list[AbstractToolset[Any]] = []

    for file_path in _iter_python_files(agent_dir / "tools"):
        mod = _import_module(file_path, agent_dir)
        stem = file_path.stem

        candidates: list[Any] = []
        for attr in ("tool", "tools", "default", stem, "execute"):
            val = getattr(mod, attr, None)
            if val is not None:
                candidates = list(val) if isinstance(val, (list, tuple)) else [val]
                break

        if not candidates:
            # Fallback: single public function or Tool defined directly in this module.
            local_defs = [
                v
                for k, v in vars(mod).items()
                if not k.startswith("_")
                and (
                    isinstance(v, (Tool, AbstractToolset))
                    or (inspect.isfunction(v) and v.__module__ == mod.__name__)
                )
            ]
            if len(local_defs) == 1:
                candidates = local_defs
            elif local_defs:
                raise ValueError(
                    f"Ambiguous exports in {file_path}: define a function named `{stem}`, "
                    "`execute`, or assign `tool = define_tool(...)`."
                )

        for item in candidates:
            if isinstance(item, Tool):
                tools.append(item)
            elif isinstance(item, AbstractToolset):
                toolsets.append(item)
            elif callable(item):
                tools.append(Tool(item, name=stem))
            else:
                raise TypeError(f"Unsupported tool export in {file_path}: {type(item).__name__}")

    return tools, toolsets


def _load_capabilities_dir(agent_dir: Path) -> list[AgentCapability[Any]]:
    """Load first-class capabilities from `agent/capabilities/*.py`."""
    caps: list[AgentCapability[Any]] = []
    for file_path in _iter_python_files(agent_dir / "capabilities"):
        mod = _import_module(file_path, agent_dir)
        extracted = _extract_capabilities_from_module(
            mod,
            ("capability", "capabilities", "default", file_path.stem),
            allow_callable=True,
        )
        if not extracted:
            raise ValueError(
                f"No capability found in {file_path}. Export an `AbstractCapability` instance "
                "(e.g., `capability = ...` or `capabilities = [...]`)."
            )
        caps.extend(extracted)
    return caps


def _load_connections(agent_dir: Path) -> tuple[list[AgentCapability[Any]], list[AbstractToolset[Any]]]:
    """Load MCP / external connections from `agent/connections/*.py`."""
    caps: list[AgentCapability[Any]] = []
    toolsets: list[AbstractToolset[Any]] = []
    for file_path in _iter_python_files(agent_dir / "connections"):
        mod = _import_module(file_path, agent_dir)
        extracted = _extract_capabilities_from_module(
            mod, ("connection", "connections", "mcp", "default", file_path.stem)
        )
        if extracted:
            caps.extend(extracted)
            continue
        for attr in ("connection", "toolset", "default", file_path.stem):
            val = getattr(mod, attr, None)
            if isinstance(val, AbstractToolset):
                toolsets.append(val)
                break
    return caps, toolsets


def _load_hooks(agent_dir: Path) -> list[AgentCapability[Any]]:
    """Load lifecycle hooks (`Hooks` or `AbstractCapability`) from `agent/hooks/*.py`."""
    caps: list[AgentCapability[Any]] = []
    for file_path in _iter_python_files(agent_dir / "hooks"):
        mod = _import_module(file_path, agent_dir)
        extracted = _extract_capabilities_from_module(
            mod, ("hooks", "hook", "capability", "default", file_path.stem)
        )
        if not extracted:
            raise ValueError(
                f"No hooks capability found in {file_path}. Export a `Hooks()` or `AbstractCapability`."
            )
        caps.extend(extracted)
    return caps


def _load_skills(agent_dir: Path) -> list[AgentCapability[Any]]:
    """Load skills from `agent/skills/`:
    - `<name>/SKILL.md` directories via `pydantic_ai_harness.Skills(read_files=True)`
    - flat `<name>.md` files as deferred `Capability(defer_loading=True)`
    - programmatic `<name>.py` modules via `define_skill(...)` / `Capability`
    """
    skills_dir = agent_dir / "skills"
    if not skills_dir.is_dir():
        return []

    caps: list[AgentCapability[Any]] = []

    has_packaged = any(
        child.is_dir() and (child / "SKILL.md").is_file() for child in skills_dir.iterdir()
    )
    if has_packaged:
        caps.append(
            Skills(
                skills_dir.resolve(),
                workspace=LocalWorkspaceBackend(agent_dir.resolve()),
                read_files=True,
            )
        )

    for md_file in sorted(skills_dir.glob("*.md")):
        meta, body = _parse_markdown_frontmatter(md_file.read_text(encoding="utf-8"))
        skill_name = str(meta.get("name") or md_file.stem)
        description = str(meta.get("description") or f"Load the `{skill_name}` skill instructions.")
        if meta.get("when_to_use"):
            description = f"{description} Use when: {meta['when_to_use']}"
        caps.append(
            Capability(
                id=skill_name,
                description=description,
                instructions=body,
                defer_loading=True,
            )
        )

    for py_file in _iter_python_files(skills_dir):
        mod = _import_module(py_file, agent_dir)
        extracted = _extract_capabilities_from_module(
            mod, ("skill", "skills", "default", py_file.stem)
        )
        for item in extracted:
            if isinstance(item, Capability) and item.id is None:
                item.id = py_file.stem
            caps.append(item)

    return caps


def _load_subagents(
    agent_dir: Path,
    *,
    inherited_model: Model | KnownModelName | str,
    inherited_provider: str | None = None,
) -> SubAgents[Any] | None:
    """Recursively load `agent/subagents/<name>/` directories (and any flat `.md` subagents)."""
    subagents_dir = agent_dir / "subagents"
    if not subagents_dir.is_dir():
        return None

    sub_list: list[SubAgent[Any]] = []
    for child in sorted(subagents_dir.iterdir()):
        if child.is_dir() and not child.name.startswith((".", "_")):
            child_agent = load_agent(
                child,
                default_model=inherited_model,
                provider=inherited_provider,
            )
            sub_list.append(
                SubAgent(
                    child_agent,
                    name=child_agent.name or child.name,
                    description=child_agent.description,
                )
            )

    has_md_subagents = any(p.is_file() and p.suffix == ".md" for p in subagents_dir.iterdir())
    if not sub_list and not has_md_subagents:
        return None

    if has_md_subagents:
        return SubAgents(
            agents=sub_list,
            agent_folders=[subagents_dir.resolve()],
            workspace=LocalWorkspaceBackend(agent_dir.resolve()),
        )
    return SubAgents(agents=sub_list)


def _resolve_workspace(agent_dir: Path, config: AgentConfig, caps: Sequence[AgentCapability[Any]]) -> Path | None:
    """Determine if a `LocalWorkspace` should be attached automatically."""
    if any(isinstance(c, LocalWorkspace) for c in caps):
        return None
    if config.workspace is False:
        return None
    if isinstance(config.workspace, (str, Path)):
        p = Path(config.workspace)
        return p if p.is_absolute() else (agent_dir / p).resolve()
    default_ws = agent_dir / "workspace"
    if config.workspace is True or default_ws.is_dir():
        return default_ws.resolve()
    return None


def load_agent(
    path: str | Path = "agent",
    *,
    model: Model | KnownModelName | str | None = None,
    provider: str | None = None,
    default_model: Model | KnownModelName | str = DEFAULT_MODEL,
    capabilities: Sequence[AgentCapability[Any]] = (),
    deps_type: type[Any] | None = None,
    output_type: Any = None,
) -> Agent[Any, Any]:
    """Compile an eve-style `agent/` directory into a native `pydantic_ai.Agent`.

    Capabilities are first-class citizens and compose cleanly from:
    1. `agent/agent.py` (`define_agent(capabilities=[...])`)
    2. `agent/capabilities/*.py`
    3. `agent/connections/*.py` (MCP servers)
    4. `agent/hooks/*.py` (`Hooks` / `AbstractCapability`)
    5. `agent/skills/` (`SKILL.md` packages, flat `.md`, programmatic `.py`)
    6. `agent/subagents/` (recursive `load_agent` -> `SubAgents`)
    7. `agent/workspace/` (`LocalWorkspace`) & `reasoning` (`Thinking`)
    8. Extra runtime `capabilities=[...]` passed to `load_agent()`
    """
    agent_dir = Path(path).resolve()
    if not agent_dir.is_dir():
        raise FileNotFoundError(f"Agent directory not found: {agent_dir}")

    config, prebuilt = _load_agent_config(agent_dir)
    if prebuilt is not None:
        return prebuilt

    resolved_provider = provider if provider is not None else config.provider
    resolved_model = normalize_model(
        model if model is not None else (config.model or default_model),
        provider=resolved_provider,
    )
    assert resolved_model is not None

    instructions = _load_instructions(agent_dir)
    tools, tool_toolsets = _load_tools(agent_dir)
    conn_caps, conn_toolsets = _load_connections(agent_dir)

    all_capabilities: list[AgentCapability[Any]] = []
    if config.reasoning is not None:
        all_capabilities.append(Thinking(effort=config.reasoning))

    all_capabilities.extend(config.capabilities)
    all_capabilities.extend(_load_capabilities_dir(agent_dir))
    all_capabilities.extend(conn_caps)
    all_capabilities.extend(_load_hooks(agent_dir))
    all_capabilities.extend(_load_skills(agent_dir))

    subagents_cap = _load_subagents(
        agent_dir,
        inherited_model=resolved_model,
        inherited_provider=resolved_provider,
    )
    if subagents_cap is not None:
        all_capabilities.append(subagents_cap)

    all_capabilities.extend(capabilities)

    ws_path = _resolve_workspace(agent_dir, config, all_capabilities)
    if ws_path is not None:
        all_capabilities.insert(0, LocalWorkspace(ws_path))

    all_toolsets = [*tool_toolsets, *conn_toolsets]

    return Agent(
        resolved_model,
        name=config.name or agent_dir.name,
        description=config.description,
        instructions=instructions or None,
        tools=tools,
        toolsets=all_toolsets or None,
        capabilities=all_capabilities or None,
        deps_type=deps_type if deps_type is not None else config.deps_type,
        output_type=output_type if output_type is not None else config.output_type,
        model_settings=config.model_settings,
        retries=config.retries,
        **config.extra,
    )


def inspect_agent(path: str | Path = "agent") -> AgentManifest:
    """Inspect an agent directory without executing any LLM calls."""
    agent_dir = Path(path).resolve()
    if not agent_dir.is_dir():
        raise FileNotFoundError(f"Agent directory not found: {agent_dir}")

    config, _ = _load_agent_config(agent_dir)
    instructions_files = [
        p for p in (agent_dir / "instructions.md", agent_dir / "instructions.py") if p.is_file()
    ]
    tools = [p.stem for p in _iter_python_files(agent_dir / "tools")]
    capabilities = [p.stem for p in _iter_python_files(agent_dir / "capabilities")]
    if config.capabilities:
        capabilities = [
            *(type(c).__name__ for c in config.capabilities),
            *capabilities,
        ]
    connections = [p.stem for p in _iter_python_files(agent_dir / "connections")]
    hooks = [p.stem for p in _iter_python_files(agent_dir / "hooks")]

    skills: list[str] = []
    skills_dir = agent_dir / "skills"
    if skills_dir.is_dir():
        for child in sorted(skills_dir.iterdir()):
            if child.is_dir() and (child / "SKILL.md").is_file():
                skills.append(child.name)
            elif child.is_file() and child.suffix in (".md", ".py") and not child.name.startswith("_"):
                skills.append(child.stem)

    subagents: list[str] = []
    subagents_dir = agent_dir / "subagents"
    if subagents_dir.is_dir():
        for child in sorted(subagents_dir.iterdir()):
            if child.is_dir() and not child.name.startswith((".", "_")):
                subagents.append(child.name)
            elif child.is_file() and child.suffix == ".md":
                subagents.append(child.stem)

    ws = _resolve_workspace(agent_dir, config, config.capabilities)
    model_str = (
        str(normalize_model(config.model, provider=config.provider))
        if config.model is not None
        else None
    )

    return AgentManifest(
        root=agent_dir,
        name=config.name or agent_dir.name,
        model=model_str,
        description=config.description,
        instructions_files=instructions_files,
        tools=tools,
        capabilities=capabilities,
        skills=skills,
        subagents=subagents,
        connections=connections,
        hooks=hooks,
        workspace=ws,
    )


__all__ = ["AgentManifest", "inspect_agent", "load_agent"]
