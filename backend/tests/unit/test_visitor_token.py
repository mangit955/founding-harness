from uuid import uuid4

import jwt
import pytest

from founding.core.identity import InvalidToken, issue_visitor_token, verify_visitor_token


def test_round_trip_keeps_org_and_agent_and_gives_each_visitor_an_id() -> None:
    org_id, agent_id = uuid4(), uuid4()
    first = verify_visitor_token(issue_visitor_token(org_id, agent_id))
    second = verify_visitor_token(issue_visitor_token(org_id, agent_id))
    assert (first.kind, first.org_id, first.agent_id) == ("visitor", org_id, agent_id)
    assert first.subject and first.subject != second.subject


def test_a_token_signed_with_another_key_is_rejected() -> None:
    forged = jwt.encode(
        {"sub": "x", "org": str(uuid4()), "agent": str(uuid4()), "aud": "founding:visitor"},
        "wrong-key-0123456789abcdef0123456789",
        "HS256",
    )
    with pytest.raises(InvalidToken):
        verify_visitor_token(forged)


def test_garbage_is_rejected() -> None:
    with pytest.raises(InvalidToken):
        verify_visitor_token("not-a-token")
