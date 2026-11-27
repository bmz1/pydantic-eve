"""Declarative primitives for authoring filesystem-first pydantic-eve agents."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic_ai.capabilities import (
    AbstractCapability,
    AgentCapability,
    Capability,
    Hooks,
    LocalWorkspace,
    MCP,
    Thinking,
)
from pydantic_ai.models import KnownModelName, Model
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.providers.openrouter import OpenRouterProvider
from pydantic_ai.settings import ModelSettings, ThinkingLevel
from pydantic_ai.tools import Tool, ToolFuncEither

DEFAULT_MODEL = "openai:gpt-4o"

# Common provider prefixes used in eve.dev's `provider/model` syntax.
_EVE_PROVIDER_MAP: dict[str, str] = {
    "openai": "openai",
    "anthropic": "anthropic",
    "google": "google-gla",
    "google-gla": "google-gla",
    "google-vertex": "google-vertex",
    "groq": "groq",
    "mistral": "mistral",
    "deepseek": "deepseek",
    "cohere": "cohere",
    "bedrock": "bedrock",
    "xai": "xai",
    "openrouter": "openrouter",
}

_OPENROUTER_PROVIDER_ALIAS: dict[str, str] = {
    "google-gla": "google",
    "google-vertex": "google",
}


def openrouter(
    model_name: str,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    app_url: str | None = None,
    app_title: str | None = None,
) -> OpenRouterModel:
    """Construct an `OpenRouterModel` backed by `OpenRouterProvider` (`OPENROUTER_API_KEY`)."""
    clean_name = model_name.removeprefix("openrouter:").removeprefix("openrouter/")
    if ":" in clean_name and "/" not in clean_name:
        prov, _, rest = clean_name.partition(":")
        clean_name = f"{_OPENROUTER_PROVIDER_ALIAS.get(prov, prov)}/{rest}"
    provider = OpenRouterProvider(
        api_key=api_key,
        base_url=base_url,
        app_url=app_url,
        app_title=app_title,
    )
    return OpenRouterModel(clean_name, provider=provider)


def normalize_model(
    model: Model | KnownModelName | str | None,
    *,
    provider: str | None = None,
) -> Model | KnownModelName | str | None:
    """Normalize `eve.dev` `provider/model` strings into Pydantic AI `provider:model` form.

    Supports OpenRouter natively (`openrouter:anthropic/claude-sonnet-4-6`,
    `openrouter/anthropic/claude-sonnet-4-6`, or `provider='openrouter'`).
    """
    if not isinstance(model, str):
        return model

    if provider == "openrouter":
        if model.startswith("openrouter:"):
            return model
        if model.startswith("openrouter/"):
            return f"openrouter:{model.removeprefix('openrouter/')}"
        if ":" in model:
            prov, _, rest = model.partition(":")
            return f"openrouter:{_OPENROUTER_PROVIDER_ALIAS.get(prov, prov)}/{rest}"
        return f"openrouter:{model}"

    if ":" in model or "/" not in model:
        return model
    prov, _, rest = model.partition("/")
    mapped = _EVE_PROVIDER_MAP.get(prov)
    if mapped is not None and rest:
        return f"{mapped}:{rest}"
    return model


@dataclass
class AgentConfig:
    """Runtime configuration returned by `define_agent()` in `agent/agent.py`."""

    model: Model | KnownModelName | str | None = None
    provider: str | None = None
    name: str | None = None
    description: str | None = None
    reasoning: ThinkingLevel | None = None
    capabilities: Sequence[AgentCapability[Any]] = ()
    deps_type: type[Any] = type(None)
    output_type: Any = str
    model_settings: ModelSettings | None = None
    workspace: str | Path | bool | None = None
    retries: int = 1
    extra: dict[str, Any] = field(default_factory=dict)


def define_agent(
    *,
    model: Model | KnownModelName | str | None = None,
    provider: str | None = None,
    name: str | None = None,
    description: str | None = None,
    reasoning: ThinkingLevel | None = None,
    capabilities: Sequence[AgentCapability[Any]] = (),
    deps_type: type[Any] = type(None),
    output_type: Any = str,
    model_settings: ModelSettings | None = None,
    workspace: str | Path | bool | None = None,
    retries: int = 1,
    **extra: Any,
) -> AgentConfig:
    """Define additive runtime configuration for an agent directory (`agent/agent.py`)."""
    return AgentConfig(
        model=model,
        provider=provider,
        name=name,
        description=description,
        reasoning=reasoning,
        capabilities=tuple(capabilities),
        deps_type=deps_type,
        output_type=output_type,
        model_settings=model_settings,
        workspace=workspace,
        retries=retries,
        extra=extra,
    )


def define_tool(
    function: ToolFuncEither[Any, ...],
    *,
    name: str | None = None,
    description: str | None = None,
    takes_ctx: bool | None = None,
    requires_approval: bool = False,
    max_retries: int | None = None,
    strict: bool | None = None,
    metadata: dict[str, Any] | None = None,
) -> Tool[Any]:
    """Wrap a typed Python function as a Pydantic AI `Tool` with optional metadata."""
    return Tool(
        function,
        takes_ctx=takes_ctx,
        max_retries=max_retries,
        name=name,
        description=description,
        strict=strict,
        requires_approval=requires_approval,
        metadata=metadata,
    )


def define_skill(
    *,
    description: str,
    content: str,
    name: str | None = None,
    tools: Sequence[Tool[Any] | ToolFuncEither[Any, ...]] = (),
) -> Capability[Any]:
    """Define a programmatic on-demand skill (`defer_loading=True`) in `agent/skills/<name>.py`."""
    return Capability(
        id=name,
        description=description,
        instructions=content,
        tools=tools,
        defer_loading=True,
    )


def define_mcp(
    url: str | None = None,
    *,
    local: Any = None,
    id: str | None = None,
    headers: dict[str, str] | Callable[..., Any] | None = None,
    authorization_token: str | Callable[..., Any] | None = None,
    allowed_tools: list[str] | None = None,
    tool_prefix: str | bool | None = None,
    description: str | None = None,
    defer_loading: bool = False,
) -> MCP[Any]:
    """Define an MCP server capability in `agent/connections/<name>.py`."""
    return MCP(
        url=url,
        local=local,
        id=id,
        headers=headers,
        authorization_token=authorization_token,
        allowed_tools=allowed_tools,
        tool_prefix=tool_prefix,
        description=description,
        defer_loading=defer_loading,
    )


__all__ = [
    "DEFAULT_MODEL",
    "AbstractCapability",
    "AgentCapability",
    "AgentConfig",
    "Capability",
    "Hooks",
    "LocalWorkspace",
    "MCP",
    "OpenRouterModel",
    "OpenRouterProvider",
    "Thinking",
    "define_agent",
    "define_mcp",
    "define_skill",
    "define_tool",
    "normalize_model",
    "openrouter",
]
