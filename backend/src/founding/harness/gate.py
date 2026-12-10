"""The tool gate: every Tool call the model makes passes through here first.

The model only ever sees the Version's Tools. If it names any other Tool, PydanticAI answers
"unknown tool" before the gate is reached, so that call never runs (and isn't recorded).
The gate then re-checks every call to a listed Tool: who is asking, which Org, and the Tool's
own preconditions (consent, in slice 3). Every call it sees, allowed or denied, is recorded.
"""

import time
from dataclasses import dataclass
from typing import Any, Literal

from pydantic_ai import ModelRetry, RunContext, Tool, ToolDenied
from pydantic_ai.toolsets import AbstractToolset, FunctionToolset, ToolsetTool, WrapperToolset

from founding.core.telemetry import get_logger, redact_values
from founding.harness.catalog import Catalog
from founding.harness.deps import ToolCallRecord, TurnDeps

log = get_logger(__name__)


def denial_reason(catalog: Catalog, tool_name: str, deps: TurnDeps) -> str | None:
    """Why this call must not run, or None if it may. Pure: easy to test on its own."""
    if tool_name not in deps.config.tools:
        return f"The tool '{tool_name}' is not enabled for this agent."
    spec = catalog.tools.get(tool_name)
    if spec is None:
        return f"The tool '{tool_name}' does not exist."
    if deps.principal.kind not in spec.allowed_principals:
        return f"The tool '{tool_name}' is not available to a {deps.principal.kind}."
    if deps.principal.org_id != deps.org_id:
        return "This conversation belongs to another organisation."
    if spec.precondition is not None:
        return spec.precondition(deps)
    return None


@dataclass
class ToolGate(WrapperToolset[TurnDeps]):
    catalog: Catalog

    async def call_tool(
        self,
        name: str,
        tool_args: dict[str, Any],
        ctx: RunContext[TurnDeps],
        tool: ToolsetTool[TurnDeps],
    ) -> Any:
        started = time.perf_counter()
        reason = denial_reason(self.catalog, name, ctx.deps)
        if reason is not None:
            _record(ctx.deps, name, tool_args, "denied", reason, started)
            log.warning("tool_denied", tool=name, reason=reason)
            return ToolDenied(reason)
        try:
            result = await super().call_tool(name, tool_args, ctx, tool)
        except ModelRetry:
            raise  # the tool asked the model to fix its arguments; PydanticAI handles it
        except Exception as error:
            # A broken Tool must not crash the Turn: the model is told and can recover.
            _record(ctx.deps, name, tool_args, "error", type(error).__name__, started)
            log.exception("tool_error", tool=name)
            return f"The tool '{name}' failed. Do not retry it; continue without it."
        _record(ctx.deps, name, tool_args, "ok", None, started)
        return result


def build_toolset(catalog: Catalog, tool_ids: list[str]) -> AbstractToolset[TurnDeps]:
    """Only the given Tools (the Version's) are registered with the model, wrapped in the gate."""
    tools = [Tool(catalog.tools[tool_id].function, name=tool_id) for tool_id in tool_ids]
    return ToolGate(FunctionToolset(tools), catalog=catalog)


def _record(
    deps: TurnDeps,
    tool: str,
    args: dict[str, Any],
    status: Literal["ok", "denied", "error"],
    detail: str | None,
    started: float,
) -> None:
    # Arguments can contain personal data (an email), so they are redacted before storage.
    safe_args = redact_values(args)
    latency_ms = int((time.perf_counter() - started) * 1000)
    deps.tool_calls.append(ToolCallRecord(tool, safe_args, status, detail, latency_ms))
