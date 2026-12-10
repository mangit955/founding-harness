import json

import pytest
import structlog

from founding.core.telemetry import configure_logging, redact


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("mail me at jane.doe+x@acme.io", "mail me at [email]"),
        ("call +1 (415) 555-0134 today", "call [phone] today"),
        ("the Growth tier costs $499", "the Growth tier costs $499"),
        ("order 2026 shipped", "order 2026 shipped"),
        # Ids are not phone numbers: log lines must keep them intact to stay traceable.
        (
            "turn 1faa4a0c-0533-4836-96aa-4721c950abcd finished",
            "turn 1faa4a0c-0533-4836-96aa-4721c950abcd finished",
        ),
    ],
)
def test_redact(text: str, expected: str) -> None:
    assert redact(text) == expected


def test_log_lines_never_contain_raw_pii(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    structlog.get_logger().info(
        "lead saved", email="jane@acme.io", note={"phone": "+44 20 7946 0958"}
    )
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["email"] == "[email]"
    assert line["note"]["phone"] == "[phone]"
