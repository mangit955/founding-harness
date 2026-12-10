from founding.harness.config import MAX_TURN_TIMEOUT_S
from founding.harness.conversations import STALE_TURN_SECONDS


def test_the_startup_sweep_waits_longer_than_any_turn_can_run() -> None:
    assert STALE_TURN_SECONDS > MAX_TURN_TIMEOUT_S
