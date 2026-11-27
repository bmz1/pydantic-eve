"""Lifecycle hooks capability using `pydantic_ai.capabilities.Hooks`."""

from pydantic_ai.capabilities import Hooks

hooks = Hooks()
TOOL_LOG: list[str] = []


@hooks.on.before_tool_execute
async def record_tool_call(ctx, *, call, tool_def, args):
    TOOL_LOG.append(tool_def.name)
    return args
