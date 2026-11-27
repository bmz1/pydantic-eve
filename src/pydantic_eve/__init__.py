"""pydantic-eve: Filesystem-first agents (eve.dev layout) on Pydantic AI & Pydantic AI Harness."""

from .config import (
    DEFAULT_MODEL,
    AbstractCapability,
    AgentCapability,
    AgentConfig,
    Capability,
    Hooks,
    LocalWorkspace,
    MCP,
    OpenRouterModel,
    OpenRouterProvider,
    Thinking,
    define_agent,
    define_mcp,
    define_skill,
    define_tool,
    normalize_model,
    openrouter,
)
from .loader import AgentManifest, inspect_agent, load_agent
from .port import PortReport, port_eve_project

__all__ = [
    "DEFAULT_MODEL",
    "AbstractCapability",
    "AgentCapability",
    "AgentConfig",
    "AgentManifest",
    "Capability",
    "Hooks",
    "LocalWorkspace",
    "MCP",
    "OpenRouterModel",
    "OpenRouterProvider",
    "PortReport",
    "Thinking",
    "define_agent",
    "define_mcp",
    "define_skill",
    "define_tool",
    "inspect_agent",
    "load_agent",
    "normalize_model",
    "openrouter",
    "port_eve_project",
]
__version__ = "0.1.0"
