import json
import secrets
from collections.abc import Iterator
from uuid import UUID

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import SecretStr
from pydantic_ai import Agent

from founding.core.db import get_sessionmaker
from founding.core.settings import Settings
from founding.core.telemetry import register_secrets
from founding.core.tracing import DisabledTracer, LangfuseTracer, build_tracer, langfuse_tracer
from founding.harness.conversations import Turn
from tests.conftest import ChatClientFactory, SeededOrg, start_chat
from tests.fakes import grounded_model
from tests.sdr_script import say

EMAIL = "dana.whitfield@orbital.example"
PHONE = "+44 20 7946 0958"
SECRET = "sk-or-v1-tracing-sentinel-" + secrets.token_hex(12)


@pytest.fixture
def exported() -> Iterator[tuple[LangfuseTracer, InMemorySpanExporter]]:
    exporter = InMemorySpanExporter()
    settings = Settings(
        langfuse_public_key="pk-lf-test",
        langfuse_secret_key=SecretStr("sk-lf-test-not-sent-anywhere"),
        langfuse_host="http://127.0.0.1:9",
    )
    register_secrets([SECRET])
    tracer = langfuse_tracer(settings, span_exporter=exporter)
    yield tracer, exporter
    tracer.client.shutdown()
    Agent.instrument_all(False)


def attribute_text(exporter: InMemorySpanExporter) -> str:
    return json.dumps(
        [dict(span.attributes or {}) for span in exporter.get_finished_spans()], default=str
    )


async def test_a_turn_is_traced_with_version_metadata_and_masked_pii(
    chat_client: ChatClientFactory,
    fluxgate: SeededOrg,
    exported: tuple[LangfuseTracer, InMemorySpanExporter],
) -> None:
    tracer, exporter = exported
    text = f"I'm Dana, {EMAIL}, call me on {PHONE}. My key is {SECRET}. How much is Growth?"
    async with chat_client(grounded_model(), tracer=tracer) as http:
        headers, conversation_id = await start_chat(http, fluxgate)
        turn = await say(http, headers, conversation_id, text, "m1")
    tracer.flush()

    spans = exporter.get_finished_spans()
    scopes = {span.instrumentation_scope.name for span in spans if span.instrumentation_scope}
    assert "pydantic-ai" in scopes
    dumped = attribute_text(exporter)
    assert "How much is Growth" in dumped
    assert "[email]" in dumped and "[phone]" in dumped and "[secret]" in dumped
    assert EMAIL not in dumped
    assert PHONE not in dumped
    assert SECRET not in dumped

    root = next(span for span in spans if span.name == "turn")
    attributes = dict(root.attributes or {})
    assert json.loads(str(attributes["langfuse.trace.metadata.version"])) == "1"
    assert len(json.loads(str(attributes["langfuse.trace.metadata.config_hash"]))) == 64
    assert json.loads(str(attributes["langfuse.trace.metadata.channel"])) == "live"
    async with get_sessionmaker()() as session:
        row = await session.get_one(Turn, UUID(turn["turn_id"]))
    assert row.trace_id == format(root.context.trace_id, "032x")


def test_tracing_is_off_without_langfuse_keys() -> None:
    settings = Settings(langfuse_public_key=None, langfuse_secret_key=None)
    assert isinstance(build_tracer(settings), DisabledTracer)
