import pytest

from founding.apps import build_catalog
from founding.harness.consent import InvalidEmail, normalize_email
from founding.harness.context import build_instructions, describe_state
from tests.conftest import sdr_config


def test_the_model_sees_the_consent_status_and_recorded_facts_but_never_an_email() -> None:
    state = {"requirements": {"industry": {"value": "Fintech", "quote": "a fintech"}}}
    described = describe_state("given", state)
    assert "Consent to be contacted: given" in described
    assert '"industry": {"quote": "a fintech", "value": "Fintech"}' in described
    assert "@" not in described


def test_a_declined_consent_tells_the_model_not_to_ask_again() -> None:
    assert "do not ask again" in describe_state("declined", {})


def test_the_conversation_state_is_part_of_the_instructions() -> None:
    instructions = build_instructions(
        sdr_config(), build_catalog(), "CANARY-1", describe_state(None, {})
    )
    assert instructions.endswith("Consent to be contacted: not asked yet")
    assert "Skill 'lead_qualification'" in instructions


@pytest.mark.parametrize(
    ("raw", "normalized"),
    [(" Ana.Lopez@Example.COM ", "ana.lopez@example.com"), ("a+b@x.io", "a+b@x.io")],
)
def test_emails_are_normalized_for_deduplication(raw: str, normalized: str) -> None:
    assert normalize_email(raw) == normalized


@pytest.mark.parametrize("raw", ["", "ana", "ana@@example.com", "ana@example", "@example.com"])
def test_invalid_emails_are_rejected(raw: str) -> None:
    with pytest.raises(InvalidEmail):
        normalize_email(raw)


def test_the_seeded_sdr_agent_passes_catalog_validation() -> None:
    assert build_catalog().validate_config(sdr_config()) == []
