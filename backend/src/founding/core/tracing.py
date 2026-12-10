from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

from langfuse import Langfuse, propagate_attributes
from langfuse.types import (
    MaskOtelSpansParams,
    MaskOtelSpansResult,
    OtelSpanPatch,
)
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SpanExporter
from opentelemetry.util.types import AttributeValue
from pydantic_ai import Agent, InstrumentationSettings

from founding.core.settings import Settings, get_settings
from founding.core.telemetry import get_logger, redact, redact_values

log = get_logger(__name__)


@dataclass(frozen=True)
class TraceContext:
    name: str
    session_id: str
    version: str
    metadata: dict[str, str]
    tags: list[str]
    input: str


class TurnSpan(Protocol):
    trace_id: str | None

    def finish(self, output: str) -> None: ...


class Tracer(Protocol):
    enabled: bool

    def trace(self, context: TraceContext) -> AbstractContextManager[TurnSpan]: ...

    def flush(self) -> None: ...


class _NoSpan:
    trace_id: str | None = None

    def finish(self, output: str) -> None:
        return None


class DisabledTracer:
    enabled = False

    @contextmanager
    def trace(self, context: TraceContext) -> Iterator[TurnSpan]:
        yield _NoSpan()

    def flush(self) -> None:
        return None


def mask_data(*, data: Any, **_: Any) -> Any:
    return redact_values(data)


def _masked_attribute(value: AttributeValue) -> str | list[str] | None:
    if isinstance(value, str):
        masked = redact(value)
        return masked if masked != value else None
    if isinstance(value, list | tuple) and value and all(isinstance(v, str) for v in value):
        masked_items = [redact(str(v)) for v in value]
        return masked_items if masked_items != list(value) else None
    return None


def mask_spans(*, params: MaskOtelSpansParams) -> MaskOtelSpansResult:
    patches = {}
    for identifier, span in params.spans.items():
        changed: dict[str, str | list[str]] = {
            key: masked
            for key, value in span.attributes.items()
            if (masked := _masked_attribute(value)) is not None
        }
        if changed:
            patches[identifier] = OtelSpanPatch(set_attributes=changed)
    return MaskOtelSpansResult(span_patches=patches)


@dataclass
class _LangfuseSpan:
    observation: Any
    trace_id: str | None

    def finish(self, output: str) -> None:
        self.observation.update(output=output)


class LangfuseTracer:
    enabled = True

    def __init__(self, client: Langfuse) -> None:
        self.client = client

    @contextmanager
    def trace(self, context: TraceContext) -> Iterator[TurnSpan]:
        with (
            self.client.start_as_current_observation(
                name=context.name, as_type="agent", input=context.input
            ) as observation,
            propagate_attributes(
                session_id=context.session_id,
                version=context.version,
                metadata=context.metadata,
                tags=context.tags,
                trace_name=context.name,
            ),
        ):
            yield _LangfuseSpan(observation, self.client.get_current_trace_id())

    def flush(self) -> None:
        self.client.flush()


def langfuse_tracer(
    settings: Settings, span_exporter: SpanExporter | None = None
) -> LangfuseTracer:
    assert settings.langfuse_secret_key is not None
    provider = TracerProvider()
    client = Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key.get_secret_value(),
        base_url=settings.langfuse_host,
        environment=settings.environment,
        mask=mask_data,
        mask_otel_spans=mask_spans,
        tracer_provider=provider,
        span_exporter=span_exporter,
    )
    Agent.instrument_all(InstrumentationSettings(tracer_provider=provider))
    return LangfuseTracer(client)


def build_tracer(settings: Settings) -> Tracer:
    if not settings.tracing_configured:
        log.info("tracing_disabled", reason="LANGFUSE_PUBLIC_KEY or LANGFUSE_SECRET_KEY not set")
        return DisabledTracer()
    log.info("tracing_enabled", host=settings.langfuse_host)
    return langfuse_tracer(settings)


@lru_cache
def get_tracer() -> Tracer:
    return build_tracer(get_settings())
