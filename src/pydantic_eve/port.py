"""Port an `eve.dev` TypeScript `agent/` directory into a Python `pydantic-eve` layout."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .config import normalize_model

_SKIPPED_HOST_DIRS = ("channels", "schedules", "sandbox")

_ZOD_FIELD_RE = re.compile(
    r"^\s*(?P<name>[a-zA-Z_][a-zA-Z0-9_]*)\s*:\s*z\.(?P<kind>string|number|boolean|array|enum|record|object)\s*\((?P<inner>[^)]*)\)(?P<chain>[^,\n]*)",
    re.MULTILINE,
)


@dataclass
class PortReport:
    """Summary of what `port_eve_project` migrated, stubbed, or skipped."""

    source: Path
    destination: Path
    copied: list[Path] = field(default_factory=list)
    generated: list[Path] = field(default_factory=list)
    todos: list[Path] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def _extract_string_field(src: str, key: str) -> str | None:
    """Extract a simple JS/TS string property value (`key: "..."` or `key: '...'`)."""
    match = re.search(rf"\b{re.escape(key)}\s*:\s*([\"'`])(?P<val>(?:\\.|(?!\1).)*)\1", src, re.DOTALL)
    return match.group("val").strip() if match else None


def _zod_to_py_type(kind: str, inner: str, chain: str) -> tuple[str, bool]:
    """Map common Zod primitives to Python type annotations + optionality."""
    base_map = {
        "string": "str",
        "number": "float",
        "boolean": "bool",
        "array": "list[str]" if "z.string" in inner else "list[object]",
        "enum": "str",
        "record": "dict[str, object]",
        "object": "dict[str, object]",
    }
    py_type = base_map.get(kind, "object")
    if kind == "number" and ".int(" in chain:
        py_type = "int"
    optional = ".optional(" in chain or ".nullable(" in chain or ".default(" in chain
    if optional:
        return f"{py_type} | None", True
    return py_type, False


def _port_agent_ts(ts_file: Path, out_file: Path, report: PortReport) -> None:
    src = ts_file.read_text(encoding="utf-8")
    model = _extract_string_field(src, "model")
    reasoning = _extract_string_field(src, "reasoning")
    name = _extract_string_field(src, "name")
    description = _extract_string_field(src, "description")

    args: list[str] = []
    if model:
        args.append(f"    model={normalize_model(model)!r},")
    if name:
        args.append(f"    name={name!r},")
    if description:
        args.append(f"    description={description!r},")
    if reasoning:
        args.append(f"    reasoning={reasoning!r},")

    body = "\n".join(args)
    content = (
        f'"""Ported from {ts_file.name}."""\n\n'
        "from pydantic_eve import define_agent\n\n"
        f"agent = define_agent(\n{body}\n)\n"
        if body
        else f'"""Ported from {ts_file.name}."""\n\nfrom pydantic_eve import define_agent\n\nagent = define_agent()\n'
    )
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(content, encoding="utf-8")
    report.generated.append(out_file)


def _port_tool_ts(ts_file: Path, out_file: Path, report: PortReport) -> None:
    src = ts_file.read_text(encoding="utf-8")
    fn_name = ts_file.stem.replace("-", "_")
    description = _extract_string_field(src, "description") or f"Ported tool `{fn_name}`."

    required_params: list[str] = []
    optional_params: list[str] = []
    schema_block = re.search(r"inputSchema\s*:\s*z\.object\s*\(\s*\{(?P<body>.*?)\}\s*\)", src, re.DOTALL)
    if schema_block:
        for m in _ZOD_FIELD_RE.finditer(schema_block.group("body")):
            py_type, is_opt = _zod_to_py_type(m.group("kind"), m.group("inner"), m.group("chain"))
            if is_opt:
                optional_params.append(f"{m.group('name')}: {py_type} = None")
            else:
                required_params.append(f"{m.group('name')}: {py_type}")

    params = ", ".join([*required_params, *optional_params])
    commented_src = "\n".join(f"    # {line}" if line.strip() else "    #" for line in src.strip().splitlines())

    content = (
        f'"""Ported from {ts_file.name}."""\n\n'
        "from __future__ import annotations\n\n"
        f"async def {fn_name}({params}) -> dict[str, object]:\n"
        f'    """{description}"""\n'
        "    # TODO: Port TypeScript execute() logic to Python.\n"
        "    # Original TypeScript source:\n"
        f"{commented_src}\n"
        f'    raise NotImplementedError("Port logic from {ts_file.name}")\n'
    )
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(content, encoding="utf-8")
    report.generated.append(out_file)
    report.todos.append(out_file)


def _port_connection_ts(ts_file: Path, out_file: Path, report: PortReport) -> None:
    src = ts_file.read_text(encoding="utf-8")
    url = _extract_string_field(src, "url") or "https://example.com/mcp"
    prefix = _extract_string_field(src, "toolPrefix") or _extract_string_field(src, "prefix")
    extra = f",\n    tool_prefix={prefix!r}" if prefix else ""

    content = (
        f'"""Ported MCP connection from {ts_file.name}."""\n\n'
        "from pydantic_eve import define_mcp\n\n"
        "connection = define_mcp(\n"
        f"    url={url!r},\n"
        f"    id={ts_file.stem!r}{extra},\n"
        ")\n"
    )
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(content, encoding="utf-8")
    report.generated.append(out_file)


def _port_hook_ts(ts_file: Path, out_file: Path, report: PortReport) -> None:
    src = ts_file.read_text(encoding="utf-8")
    commented_src = "\n".join(f"# {line}" if line.strip() else "#" for line in src.strip().splitlines())
    content = (
        f'"""Ported hooks from {ts_file.name}."""\n\n'
        "from pydantic_ai.capabilities import Hooks\n\n"
        "hooks = Hooks()\n\n"
        "# TODO: Wire lifecycle callbacks with @hooks.on.before_run, @hooks.on.after_run,\n"
        "# @hooks.on.before_tool_execute, @hooks.on.after_tool_execute, or @hooks.on.event.\n"
        "# Original TypeScript source:\n"
        f"{commented_src}\n"
    )
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(content, encoding="utf-8")
    report.generated.append(out_file)
    report.todos.append(out_file)


def _port_skill_ts(ts_file: Path, out_file: Path, report: PortReport) -> None:
    src = ts_file.read_text(encoding="utf-8")
    description = _extract_string_field(src, "description") or f"Ported skill `{ts_file.stem}`."
    content_val = _extract_string_field(src, "content") or ""
    py_content = (
        f'"""Ported skill from {ts_file.name}."""\n\n'
        "from pydantic_eve import define_skill\n\n"
        "skill = define_skill(\n"
        f"    name={ts_file.stem!r},\n"
        f"    description={description!r},\n"
        f"    content={content_val!r},\n"
        ")\n"
    )
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(py_content, encoding="utf-8")
    report.generated.append(out_file)


def _copy_tree(src_dir: Path, dst_dir: Path, report: PortReport) -> None:
    for item in sorted(src_dir.rglob("*")):
        if item.is_file():
            rel = item.relative_to(src_dir)
            target = dst_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            report.copied.append(target)


def _port_agent_dir(src_agent: Path, dst_agent: Path, report: PortReport) -> None:
    dst_agent.mkdir(parents=True, exist_ok=True)

    # 1. instructions.md
    md_inst = src_agent / "instructions.md"
    if md_inst.is_file():
        target = dst_agent / "instructions.md"
        shutil.copy2(md_inst, target)
        report.copied.append(target)

    # 2. agent.ts -> agent.py
    agent_ts = src_agent / "agent.ts"
    if agent_ts.is_file():
        _port_agent_ts(agent_ts, dst_agent / "agent.py", report)

    # 3. tools/*.ts -> tools/*.py
    tools_dir = src_agent / "tools"
    if tools_dir.is_dir():
        for ts_file in sorted(tools_dir.glob("*.ts")):
            _port_tool_ts(ts_file, dst_agent / "tools" / f"{ts_file.stem.replace('-', '_')}.py", report)

    # 4. skills/ (copy Markdown packages & flat .md; convert .ts)
    skills_dir = src_agent / "skills"
    if skills_dir.is_dir():
        for child in sorted(skills_dir.iterdir()):
            if child.is_dir():
                _copy_tree(child, dst_agent / "skills" / child.name, report)
            elif child.is_file() and child.suffix == ".md":
                target = dst_agent / "skills" / child.name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(child, target)
                report.copied.append(target)
            elif child.is_file() and child.suffix == ".ts":
                _port_skill_ts(child, dst_agent / "skills" / f"{child.stem.replace('-', '_')}.py", report)

    # 5. connections/*.ts -> connections/*.py
    conn_dir = src_agent / "connections"
    if conn_dir.is_dir():
        for ts_file in sorted(conn_dir.glob("*.ts")):
            _port_connection_ts(
                ts_file, dst_agent / "connections" / f"{ts_file.stem.replace('-', '_')}.py", report
            )

    # 6. hooks/*.ts -> hooks/*.py
    hooks_dir = src_agent / "hooks"
    if hooks_dir.is_dir():
        for ts_file in sorted(hooks_dir.glob("*.ts")):
            _port_hook_ts(ts_file, dst_agent / "hooks" / f"{ts_file.stem.replace('-', '_')}.py", report)

    # 7. workspace/ (verbatim)
    ws_dir = src_agent / "workspace"
    if ws_dir.is_dir():
        _copy_tree(ws_dir, dst_agent / "workspace", report)

    # 8. subagents/ (recursive!)
    sub_dir = src_agent / "subagents"
    if sub_dir.is_dir():
        for child in sorted(sub_dir.iterdir()):
            if child.is_dir() and not child.name.startswith((".", "_")):
                _port_agent_dir(child, dst_agent / "subagents" / child.name, report)
            elif child.is_file() and child.suffix == ".md":
                target = dst_agent / "subagents" / child.name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(child, target)
                report.copied.append(target)

    # 9. Note skipped host-level folders
    for skipped_name in _SKIPPED_HOST_DIRS:
        if (src_agent / skipped_name).exists():
            report.skipped.append(f"{skipped_name}/ (host runtime infra; configure separately in Python)")
    if (src_agent / "lib").is_dir() and any((src_agent / "lib").glob("*.ts")):
        report.skipped.append("lib/*.ts (shared TypeScript helpers; port manually into lib/*.py)")


def port_eve_project(source: str | Path, destination: str | Path) -> PortReport:
    """Port an `eve.dev` TypeScript project (or its `agent/` directory) to Python `pydantic-eve`."""
    src_path = Path(source).resolve()
    if not src_path.is_dir():
        raise FileNotFoundError(f"Source directory not found: {src_path}")

    # Accept either a repo root containing `agent/` or the `agent/` folder directly.
    src_agent = src_path / "agent" if (src_path / "agent").is_dir() else src_path
    dst_path = Path(destination).resolve()

    report = PortReport(source=src_agent, destination=dst_path)
    _port_agent_dir(src_agent, dst_path, report)
    return report


__all__ = ["PortReport", "port_eve_project"]
