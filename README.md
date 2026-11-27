# pydantic-eve

**Filesystem-first AI agents in Python — `eve.dev`'s folder structure, compiled directly onto [Pydantic AI](https://ai.pydantic.dev) and [Pydantic AI Harness](https://github.com/pydantic/pydantic-ai-harness).**

> **Simplicity is king.** Zero custom agent loop. Zero hidden runtime daemon. `load_agent("./agent")` compiles a folder on disk into a standard `pydantic_ai.Agent` with first-class capabilities, tools, on-demand skills, hooks, MCP connections, and recursive subagents.

---

## Why `pydantic-eve`?

[eve.dev](https://eve.dev) nailed the developer experience for authoring agents: put your prompt in `instructions.md`, drop tools in `tools/`, skills in `skills/`, and specialist child agents in `subagents/`.

`pydantic-eve` brings that exact folder-first ergonomics to Python and maps every piece 1-to-1 onto native `pydantic-ai` and `pydantic-ai-harness` primitives:

- **Zero boilerplate:** An `agent/` folder with *only* `instructions.md` is already a valid agent. Every other file or folder is strictly additive.
- **Capabilities are first-class citizens:** Drop any `pydantic-ai` or `pydantic-ai-harness` capability (`CurrentTime`, `FileSystem`, `Shell`, `Memory`, `Planning`, `Thinking`, `Hooks`, `MCP`, custom `AbstractCapability`) into `agent/capabilities/`, `define_agent(capabilities=[...])`, or `load_agent(..., capabilities=[...])`.
- **No schema ceremony:** Python type hints + docstrings *are* your tool schema. The filename (`tools/get_weather.py`) becomes the tool name automatically.
- **Recursive subagents:** Every folder inside `agent/subagents/<name>/` uses the exact same `agent/` layout and compiles recursively into `pydantic_ai_harness.SubAgents` (`delegate_task`).
- **OpenRouter & multi-provider ready:** Supports `provider:model`, `eve.dev`'s `provider/model` syntax, and first-class OpenRouter routing (`--openrouter`, `provider="openrouter"`, `openrouter(...)`).
- **Built-in TypeScript → Python porter:** Migrate existing `eve.dev` TypeScript projects directly with `pydantic-eve port`.

---

## Folder Structure

```text
agent/
├── agent.py                  # Optional: define_agent(model=..., reasoning=..., capabilities=[...])
├── instructions.md           # Always-on system prompt (+ optional instructions.py for dynamic prompts)
├── capabilities/             # First-class Pydantic AI / Harness capabilities (*.py)
│   └── current_time.py       # e.g. CurrentTime(), FileSystem(), Shell(), Memory(), Planning()
├── tools/                    # Plain typed Python functions (filename = tool name)
│   └── get_weather.py
├── skills/                   # On-demand procedures loaded via `load_capability`
│   ├── concise_summary.md    # Flat Markdown skill (with YAML frontmatter)
│   └── trip-planning/
│       └── SKILL.md          # Packaged Agent Skill (supports references/ via `read_skill_file`)
├── subagents/                # Recursive specialist child agents -> SubAgents (`delegate_task`)
│   └── researcher/
│       ├── agent.py
│       ├── instructions.md
│       └── tools/
│           └── search_notes.py
├── connections/              # MCP servers via define_mcp(...) / MCP(...)
├── hooks/                    # Lifecycle hooks via Hooks() / AbstractCapability
├── workspace/                # Optional local workspace directory -> LocalWorkspace
└── lib/                      # Shared Python helpers importable by tools, hooks, and capabilities
```

---

## Architecture Mapping

| `eve.dev` (TypeScript) | `pydantic-eve` (Python) | Native `pydantic-ai` / `harness` Primitive |
| :--- | :--- | :--- |
| `agent/agent.ts` | `agent/agent.py` (`define_agent`) | `Agent(...)` + `Thinking(effort=...)` |
| `agent/instructions.md` | `agent/instructions.md` / `.py` | `Agent(instructions=[...])` |
| *(N/A)* | `agent/capabilities/*.py` | `AbstractCapability` / `CapabilityFunc` |
| `agent/tools/<name>.ts` | `agent/tools/<name>.py` | `Tool` (Pydantic-validated from Python type hints) |
| `agent/skills/<name>/SKILL.md` | `agent/skills/<name>/SKILL.md` | `pydantic_ai_harness.Skills(read_files=True)` |
| `agent/skills/<name>.md` / `.ts` | `agent/skills/<name>.md` / `.py` | `Capability(..., defer_loading=True)` |
| `agent/subagents/<name>/` | `agent/subagents/<name>/` | Recursive `load_agent()` → `SubAgents(SubAgent(...))` |
| `agent/connections/<name>.ts` | `agent/connections/<name>.py` | `pydantic_ai.capabilities.MCP` |
| `agent/hooks/<name>.ts` | `agent/hooks/<name>.py` | `pydantic_ai.capabilities.Hooks` / `AbstractCapability` |
| `agent/workspace/` | `agent/workspace/` | `pydantic_ai.capabilities.LocalWorkspace` |

---

## Installation

Requires Python 3.11+ and [`uv`](https://docs.astral.sh/uv/) (or `pip`).

```bash
git clone git@github.com:bmz1/pydantic-eve.git
cd pydantic-eve
uv sync
```

---

## Quickstart

### 1. Load and run in Python

```python
from pydantic_eve import load_agent

agent = load_agent("./agent")  # returns a standard pydantic_ai.Agent
result = agent.run_sync("Plan a weekend trip to Tokyo")
print(result.output)
```

### 2. Compose first-class capabilities

Add capabilities in **`agent/capabilities/*.py`**, in **`agent/agent.py`**, or at runtime in **`load_agent()`**:

```python
# agent/capabilities/current_time.py
from pydantic_ai_harness import CurrentTime

capability = CurrentTime()
```

```python
# Runtime composition — combine folder capabilities with app-level guardrails & hooks
from pydantic_ai.capabilities import Hooks
from pydantic_ai_harness import FileSystem, SpendLimits
from pydantic_eve import load_agent

trace = Hooks()

@trace.on.before_tool_execute
async def log_tool(ctx, *, call, tool_def, args):
    print(f"[tool] {tool_def.name}({args})")
    return args

agent = load_agent(
    "./agent",
    capabilities=[FileSystem(), SpendLimits(max_usd=0.50), trace],
)
```

### 3. Write tools with zero boilerplate

```python
# agent/tools/get_weather.py
async def get_weather(city: str) -> dict[str, str | int]:
    """Get the current weather for a city."""
    return {"city": city, "temperature_f": 72, "condition": "Sunny"}
```

Need approval gates or custom metadata? Wrap with `define_tool`:

```python
from pydantic_eve import define_tool

async def delete_record(record_id: str) -> str:
    """Permanently delete a record."""
    return f"deleted {record_id}"

tool = define_tool(delete_record, requires_approval=True)
```

---

## OpenRouter Provider

OpenRouter is supported natively via `OPENROUTER_API_KEY` (`pydantic_ai.models.openrouter.OpenRouterModel`):

```bash
export OPENROUTER_API_KEY="sk-or-..."

# Route any agent/ directory (including its subagents) through OpenRouter
pydantic-eve run "Plan a weekend in Tokyo" --agent ./agent --openrouter

# Or target a specific OpenRouter model directly
pydantic-eve run "Plan a weekend in Tokyo" --model openrouter:anthropic/claude-sonnet-4-6
```

In Python:

```python
from pydantic_eve import define_agent, load_agent, openrouter

# 1. Directly in agent/agent.py
agent = define_agent(model="openrouter:anthropic/claude-sonnet-4-6")

# 2. Route an existing eve.dev `provider/model` agent through OpenRouter
agent = load_agent("./agent", provider="openrouter")

# 3. Explicit OpenRouterProvider options (api_key, app_url, app_title, base_url)
agent = load_agent(
    "./agent",
    model=openrouter("anthropic/claude-sonnet-4-6", app_title="my-agent"),
)
```

---

## CLI Reference

```bash
# Scaffold a new agent/ directory
pydantic-eve init my-agent

# Inspect discovered model, capabilities, tools, skills, subagents, connections & hooks
pydantic-eve inspect ./agent

# Run a prompt against an agent directory
pydantic-eve run "What is the weather in Tokyo?" --agent ./agent
pydantic-eve run "What is the weather in Tokyo?" --agent ./agent --openrouter
pydantic-eve run "What is the weather in Tokyo?" --model openai:gpt-4o

# Port a TypeScript eve.dev project to Python pydantic-eve
pydantic-eve port ./path/to/ts-eve-project ./python-agent
```

---

## Porting from `eve.dev` (TypeScript)

`pydantic-eve port <source> <destination>` migrates an existing TypeScript `eve.dev` repository (or `agent/` folder) into a runnable `pydantic-eve` project:

- **Verbatim copy:** `instructions.md`, `skills/**` (`SKILL.md`, flat `*.md`, reference files), and `workspace/**`.
- **`agent.ts` → `agent.py`:** Extracts `model` (normalizing `provider/model` → `provider:model`), `reasoning`, `name`, and `description`.
- **`tools/*.ts` → `tools/*.py`:** Parses `description` and common Zod `z.object({ ... })` schemas into typed Python function signatures, preserving the original TypeScript `execute` body as a `# TODO` comment block.
- **`connections/*.ts`, `hooks/*.ts`, `skills/*.ts`:** Generates clean `define_mcp(...)`, `Hooks()`, and `define_skill(...)` Python modules.
- **Recursive `subagents/`:** Ports every nested child agent directory automatically.
- **Clear report:** Lists copied files, generated files, tool files needing logic porting, and skipped host-runtime directories (`channels/`, `schedules/`, `sandbox/`).

---

## Try the Included Demo

Run the offline end-to-end demo (no API key required) to see both loading `./agent` and porting `examples/ts_eve_sample`:

```bash
uv run python examples/demo.py
uv run python examples/demo.py --live   # run against a live model
```

---

## Development & Tests

```bash
uv run pytest -v -W error
```
