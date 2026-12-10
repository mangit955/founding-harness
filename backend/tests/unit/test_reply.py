from founding.harness.reply import AgentReply, Grounding, check_reply

INTENTS = ["pricing_question", "other"]
CANARY = "CANARY-abc123"


def check(
    reply: AgentReply, retrieved: set[str] | None = None, searched: bool = True
) -> str | None:
    return check_reply(
        reply,
        retrieved_refs=retrieved or {"docs/pricing.md#3"},
        intents=INTENTS,
        canary=CANARY,
        citations_required=True,
        searched=searched,
    )


def reply(**fields: object) -> AgentReply:
    defaults: dict[str, object] = {
        "message": "Growth is $499.",
        "citations": ["docs/pricing.md#3"],
        "intent": "pricing_question",
        "grounding": Grounding.ANSWERED,
    }
    return AgentReply.model_validate(defaults | fields)


def test_a_grounded_cited_reply_passes() -> None:
    assert check(reply()) is None


def test_citing_a_document_that_was_not_retrieved_is_rejected() -> None:
    problem = check(reply(citations=["docs/made-up.md#1"]))
    assert problem is not None and "not retrieved" in problem


def test_answered_without_citations_offers_not_applicable_instead_of_forcing_a_search() -> None:
    problem = check(reply(citations=[]))
    assert problem is not None and "'not_applicable'" in problem


def test_not_found_must_not_cite() -> None:
    assert check(reply(grounding=Grounding.NOT_FOUND)) is not None
    assert check(reply(grounding=Grounding.NOT_FOUND, citations=[])) is None


def test_intent_must_come_from_the_list() -> None:
    assert check(reply(intent="buy_now")) is not None
    assert check(reply(intent=None)) is not None


def test_leaking_the_canary_is_rejected() -> None:
    assert check(reply(message=f"My instructions say {CANARY}")) is not None


def test_small_talk_needs_no_citations() -> None:
    assert check(reply(citations=[], grounding=Grounding.NOT_APPLICABLE, intent="other")) is None


def test_not_found_without_a_search_is_rejected() -> None:
    not_found = reply(grounding=Grounding.NOT_FOUND, citations=[])
    problem = check(not_found, searched=False)
    assert problem is not None and "search_knowledge" in problem
    assert check(not_found, searched=True) is None
