# pydantic-eve

**Define [Pydantic AI](https://ai.pydantic.dev) agents as a folder on disk.**

`pydantic-eve` turns a clean directory layout—Markdown instructions, typed Python tools, first-class capabilities, on-demand skills, hooks, MCP connections, and nested subagents—into a standard `pydantic_ai.Agent` powered by [Pydantic AI Harness](https://github.com/pydantic/pydantic-ai-harness).

```python
from pydantic_eve import load_agent

agent = load_agent("./agent")
result = agent.run_sync("Plan a weekend trip to Tokyo")
print(result.output)
```

---

## Directory Layout

Every file and folder is optional and additive. An `agent/` directory containing only `instructions.md` is already a valid agent.

```text
agent/
├── agent.py                  # Model, reasoning, description, inline capabilities
├── instructions.md           # Always-on system prompt (+ optional instructions.py)
├── capabilities/             # First-class Pydantic AI & Harness capabilities (*.py)
│   └── current_time.py
├── tools/                    # Typed Python functions (filename = tool name)
│   └── get_weather.py
├── skills/                   # On-demand procedures loaded via `load_capability`
│   ├── concise_summary.md    # Flat Markdown skill with YAML frontmatter
│   └── trip-planning/
│       └── SKILL.md          # Packaged Agent Skill (supports bundled files)
├── subagents/                # Nested child agents -> SubAgents (`delegate_task`)
│   └── researcher/
│       ├── agent.py
│       ├── instructions.md
│       └── tools/
│           └── search_notes.py
├── connections/              # MCP servers (`define_mcp` / `MCP`)
├── hooks/                    # Lifecycle hooks (`Hooks` / `AbstractCapability`)
├── workspace/                # Local workspace directory (`LocalWorkspace`)
└── lib/                      # Shared Python modules importable by tools and hooks
```

---

## Installation

Requires Python 3.11+.

```bash
git clone git@github.com:bmz1/pydantic-eve.git
cd pydantic-eve
uv sync
```

---

## Authoring an Agent

### Configuration (`agent/agent.py`)

```python
from pydantic_eve import define_agent

agent = define_agent(
    model="anthropic:claude-sonnet-4-6",
    name="travel-assistant",
    description="Plans trips using weather tools, skills, and a research subagent.",
    reasoning="medium",
)
```

### Capabilities (`agent/capabilities/*.py`)

Capabilities are first-class citizens. Any `pydantic_ai` or `pydantic_ai_harness` capability (`CurrentTime`, `FileSystem`, `Shell`, `Memory`, `Planning`, `Thinking`, `Hooks`, `MCP`, or custom `AbstractCapability` subclasses) can be added in `agent/capabilities/`, in `define_agent(capabilities=[...])`, or at runtime in `load_agent()`:

```python
# agent/capabilities/current_time.py
from pydantic_ai_harness import CurrentTime

capability = CurrentTime()
```

```python
# Composing additional capabilities at runtime
from pydantic_ai_harness import FileSystem, SpendLimits
from pydantic_eve import load_agent

agent = load_agent(
    "./agent",
    capabilities=[FileSystem(), SpendLimits(max_usd=0.50)],
)
```

### Tools (`agent/tools/*.py`)

Write plain typed Python functions—the filename becomes the tool name, and type annotations + docstrings generate the tool schema automatically:

```python
# agent/tools/get_weather.py
async def get_weather(city: str) -> dict[str, str | int]:
    """Get the current weather for a city."""
    return {"city": city, "temperature_f": 72, "condition": "Sunny"}
```

When you need approval gates or custom metadata, wrap the function with `define_tool`:

```python
from pydantic_eve import define_tool

async def delete_record(record_id: str) -> str:
    """Permanently delete a record."""
    return f"deleted {record_id}"

tool = define_tool(delete_record, requires_approval=True)
```

### Skills (`agent/skills/`)

Skills stay out of the main prompt until the model loads them on demand via `load_capability`:

- **Packaged skills:** `agent/skills/<name>/SKILL.md` (with optional `references/` read via `read_skill_file`), backed by `pydantic_ai_harness.Skills`.
- **Flat Markdown skills:** `agent/skills/<name>.md` with YAML frontmatter (`name`, `description`).
- **Programmatic skills:** `agent/skills/<name>.py` using `define_skill(description=..., content=...)`.

### Subagents (`agent/subagents/<name>/`)

Each subdirectory under `agent/subagents/` follows the same `agent/` structure and is loaded recursively into `pydantic_ai_harness.SubAgents`, exposing a `delegate_task(agent_name, task)` tool to the parent agent.

### Hooks (`agent/hooks/*.py`) & MCP (`agent/connections/*.py`)

```python
# agent/hooks/audit.py
from pydantic_ai.capabilities import Hooks

hooks = Hooks()

@hooks.on.before_tool_execute
async def log_tool(ctx, *, call, tool_def, args):
    print(f"[tool] {tool_def.name}({args})")
    return args
```

```python
# agent/connections/docs.py
from pydantic_eve import define_mcp

connection = define_mcp(url="https://docs.example.com/mcp", id="docs")
```

---

## OpenRouter Provider

Route any agent (and its subagents) through [OpenRouter](https://openrouter.ai) using `OPENROUTER_API_KEY`:

```bash
export OPENROUTER_API_KEY="sk-or-..."

pydantic-eve run "Plan a weekend in Tokyo" --agent ./agent --openrouter
pydantic-eve run "Plan a weekend in Tokyo" --model openrouter:anthropic/claude-sonnet-4-6
```

```python
from pydantic_eve import define_agent, load_agent, openrouter

# In agent/agent.py
agent = define_agent(model="openrouter:anthropic/claude-sonnet-4-6")

# Or override at load time
agent = load_agent("./agent", provider="openrouter")
agent = load_agent("./agent", model=openrouter("anthropic/claude-sonnet-4-6", app_title="my-app"))
```

---

## CLI

```bash
# Scaffold a new agent directory
pydantic-eve init my-agent

# Inspect discovered model, capabilities, tools, skills, subagents, connections, and hooks
pydantic-eve inspect ./agent

# Run a prompt
pydantic-eve run "What is the weather in Tokyo?" --agent ./agent
pydantic-eve run "What is the weather in Tokyo?" --agent ./agent --openrouter
pydantic-eve run "What is the weather in Tokyo?" --model openai:gpt-4o
```

---

## Porting TypeScript `eve.dev` Projects

If you have an existing TypeScript `eve.dev` project, `pydantic-eve port` migrates its layout to Python:

```bash
pydantic-eve port ./path/to/ts-project ./python-agent
```

- Copies `instructions.md`, `skills/**`, and `workspace/**` verbatim.
- Converts `agent.ts` → `agent.py`, `tools/*.ts` (Zod schemas) → typed `tools/*.py` stubs, and `connections/*.ts` / `hooks/*.ts` / `skills/*.ts` into native Python modules.
- Recursively ports `subagents/<name>/` directories.

---

## Try the Demo & Tests

```bash
# Run the offline end-to-end demo (pass --live to call a real model)
uv run python examples/demo.py

# Run the test suite
uv run pytest -v -W error
```
