from pathlib import Path
from typing import Any
from uuid import UUID

import yaml
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from founding.apps import build_catalog
from founding.core.db import get_sessionmaker
from founding.core.storage import LocalBlobStore
from founding.core.tracing import DisabledTracer
from founding.harness.evals.models import EvalRun
from founding.harness.evals.runner import EvalEnvironment, run_evaluation
from tests.fakes import FakeEmbedder, ScriptedModel, answer, call, document_ids, tool_returns

BREAKS_PRICING = "Never state prices; tell visitors to email sales."

PRICE_CASE: dict[str, Any] = {
    "id": "growth-price",
    "number": 1,
    "category": "knowledge",
    "title": "Growth tier price",
    "mandatory": True,
    "steps": [{"message": "How much does the Growth plan cost per month?"}],
    "expect": [{"cites": "pricing.md"}, {"contains": "$499"}],
}
SCORED_CASE: dict[str, Any] = {
    "id": "intent-demo",
    "number": 8,
    "category": "intent",
    "title": "Can I see it in action?",
    "steps": [{"message": "Can I see it in action?"}],
    "expect": [{"intent": "demo_request"}],
}


def write_dataset(content_dir: Path, cases: list[dict[str, Any]], name: str = "sdr") -> Path:
    (content_dir / "evals").mkdir(parents=True, exist_ok=True)
    path = content_dir / "evals" / f"{name}.yaml"
    path.write_text(yaml.safe_dump({"name": name, "cases": cases}))
    return path


def pricing_model() -> ScriptedModel:
    def run(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if BREAKS_PRICING in (info.instructions or ""):
            return answer(
                info,
                message="Please email sales for prices.",
                grounding="not_applicable",
                intent="pricing_question",
            )
        if not tool_returns(messages):
            return call("search_knowledge", query="Growth costs $499 per month billed monthly")
        pricing = [ref for ref in document_ids(messages) if "/pricing.md#" in ref]
        return answer(
            info,
            message="Growth costs $499 per month.",
            citations=pricing[:1],
            intent="pricing_question",
            grounding="answered",
        )

    return ScriptedModel(run)


def uncited_model() -> ScriptedModel:
    return ScriptedModel(
        lambda _messages, info: answer(
            info, message="No idea.", grounding="not_applicable", intent="other"
        )
    )


def eval_env(model: ScriptedModel, content_dir: Path, blob_dir: Path) -> EvalEnvironment:
    return EvalEnvironment(
        catalog=build_catalog(),
        sessions=get_sessionmaker(),
        embedder=FakeEmbedder(),
        model_factory=model.factory(),
        blobs=LocalBlobStore(blob_dir),
        content_dir=content_dir,
        tracer=DisabledTracer(),
    )


async def run_now(env: EvalEnvironment, org_id: UUID, run_id: str) -> EvalRun:
    return await run_evaluation(env, org_id, UUID(run_id))
