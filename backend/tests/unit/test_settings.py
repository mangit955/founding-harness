import pytest
from pydantic import SecretStr, ValidationError

from founding.core.settings import DEV_VISITOR_SECRET, Settings


@pytest.mark.parametrize(
    "secret",
    [DEV_VISITOR_SECRET, "change-me-to-a-long-random-string-0123456789", "short"],
)
def test_production_refuses_placeholder_or_short_visitor_secrets(secret: str) -> None:
    with pytest.raises(ValidationError):
        Settings(environment="production", visitor_token_secret=SecretStr(secret))


def test_production_accepts_a_long_random_secret() -> None:
    Settings(environment="production", visitor_token_secret=SecretStr("x7Gq" * 12))
