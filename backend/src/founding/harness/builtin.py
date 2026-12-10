"""Catalog entries every app gets: the search_knowledge Tool, grounded_answering Skill, models."""

import html
import re

from pydantic_ai import RunContext

from founding.core.telemetry import get_logger
from founding.harness.catalog import Catalog, ModelSpec, SkillSpec, ToolSpec
from founding.harness.deps import TurnDeps

log = get_logger(__name__)

# Matches "<document", "</document" and "< / document" in any letter case.
_DOCUMENT_TAG = re.compile(r"<\s*(/?)\s*document", re.IGNORECASE)

# Picked by the slice 1 comparison (docs/model-comparison.md). The first one is the default.
MODELS = [
    ModelSpec("google/gemini-2.5-flash-lite", "Gemini 2.5 Flash Lite"),
    ModelSpec("openai/gpt-oss-120b", "GPT-OSS 120B"),
    ModelSpec("mistralai/mistral-small-3.2-24b-instruct", "Mistral Small 3.2"),
    ModelSpec("nvidia/nemotron-3.5-super-vl:free", "Nemotron 3.5 Super (free)", free=True),
]
DEFAULT_MODEL = MODELS[0].id


async def search_knowledge(ctx: RunContext[TurnDeps], query: str) -> str:
    """Search the company's documents. Call this before answering any factual question.

    Args:
        query: What to look for, in plain words, e.g. "Growth plan price".
    """
    try:
        chunks = await ctx.deps.search_knowledge(query)
    except Exception:
        log.exception("knowledge_search_failed")
        ctx.deps.retrieval_failed = True
        return (
            "Knowledge search is unavailable right now. Tell the user you can't look this up "
            "at the moment, set grounding to not_found and leave citations empty."
        )
    if not chunks:
        return "No matching documents."

    blocks = []
    for chunk in chunks:
        ctx.deps.retrieved[chunk.ref] = chunk
        # Documents are untrusted data. Escape them so their text can't close the
        # <document> tag early and pose as instructions outside it.
        title = html.escape(f"{chunk.document_title} - {chunk.heading}", quote=True)
        body = _DOCUMENT_TAG.sub("&lt;\\1document", chunk.text)
        ref = html.escape(chunk.ref, quote=True)
        blocks.append(f'<document id="{ref}" title="{title}">\n{body}\n</document>')
    return "\n\n".join(blocks)


GROUNDED_ANSWERING = SkillSpec(
    id="grounded_answering",
    guidance=(
        "Before answering any question about the company, its product, pricing, integrations, "
        "security or policies, call search_knowledge. Answer only from the documents it returns "
        "and cite their ids. If they don't answer the question, say you don't know."
    ),
    required_tools=("search_knowledge",),
    requires_citations=True,
)


def register_builtins(catalog: Catalog) -> None:
    catalog.add_tool(
        ToolSpec(
            id="search_knowledge",
            function=search_knowledge,
            side_effect=False,
            allowed_principals=frozenset({"visitor", "admin", "analyst", "service"}),
            needs_knowledge_sources=True,
        )
    )
    catalog.add_skill(GROUNDED_ANSWERING)
    for model in MODELS:
        catalog.add_model(model)
