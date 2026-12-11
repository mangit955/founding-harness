import time
from dataclasses import dataclass
from typing import Any

from pydantic_ai import ModelRetry, RunContext, Tool, ToolDenied
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.toolsets import AbstractToolset, FunctionToolset, ToolsetTool, WrapperToolset
from pydantic_core import to_jsonable_python

from founding.core.telemetry import get_logger, redact_values
from founding.harness.catalog import Catalog
from founding.harness.deps import ToolCallRecord, ToolCallStatus, ToolRefused, TurnDeps

log = get_logger(__name__)

NOT_RUN_LATENCY_MS = 0


def not_enabled(tool_name: str) -> str:
    return f"The tool '{tool_name}' is not enabled for this agent."


def denial_reason(catalog: Catalog, tool_name: str, deps: TurnDeps) -> str | None:
    if tool_name not in deps.config.tools:
        return not_enabled(tool_name)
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
            _record(ctx.deps, name, tool_args, "denied", reason, _elapsed_ms(started))
            log.warning("tool_denied", tool=name, reason=reason)
            return ToolDenied(reason)
        try:
            result = await super().call_tool(name, tool_args, ctx, tool)
        except ModelRetry:
            raise
        except ToolRefused as refusal:
            ctx.deps.needs_consent = ctx.deps.needs_consent or refusal.needs_consent
            _record(ctx.deps, name, tool_args, "denied", str(refusal), _elapsed_ms(started))
            log.warning("tool_refused", tool=name, reason=str(refusal))
            return ToolDenied(str(refusal))
        except Exception as error:
            _record(ctx.deps, name, tool_args, "error", type(error).__name__, _elapsed_ms(started))
            log.exception("tool_error", tool=name)
            return f"The tool '{name}' failed. Do not retry it; continue without it."
        _record(ctx.deps, name, tool_args, "ok", None, _elapsed_ms(started))
        return result


def build_toolset(catalog: Catalog, tool_ids: list[str]) -> AbstractToolset[TurnDeps]:
    specs = [catalog.tools[tool_id] for tool_id in tool_ids]
    tools = [Tool(spec.function, name=spec.id, description=spec.description) for spec in specs]
    return ToolGate(FunctionToolset(tools), catalog=catalog)


def deny_calls_outside_the_version(
    catalog: Catalog, deps: TurnDeps, messages: list[ModelMessage]
) -> None:
    for message in messages:
        if not isinstance(message, ModelResponse):
            continue
        for part in message.tool_calls:
            name = part.tool_name
            if name not in catalog.tools or name in deps.config.tools:
                continue
            reason = not_enabled(name)
            _record(deps, name, part.args_as_dict(), "denied", reason, NOT_RUN_LATENCY_MS)
            log.warning("tool_denied", tool=name, reason=reason)


def _record(
    deps: TurnDeps,
    tool: str,
    args: dict[str, Any],
    status: ToolCallStatus,
    detail: str | None,
    latency_ms: int,
) -> None:
    safe_args = redact_values(to_jsonable_python(args))
    deps.tool_calls.append(ToolCallRecord(tool, safe_args, status, detail, latency_ms))


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
