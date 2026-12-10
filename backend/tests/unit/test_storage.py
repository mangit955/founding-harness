from pathlib import Path

import pytest

from founding.core.storage import InvalidBlobKey, LocalBlobStore


def test_round_trip(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    store.put("versions/agent-1/v1.json", b'{"ok": true}')
    assert store.get("versions/agent-1/v1.json") == b'{"ok": true}'


@pytest.mark.parametrize("key", ["../escape", "/etc/passwd", "a/../../b", "", "a//b", ".hidden"])
def test_rejects_keys_that_could_escape_the_root(tmp_path: Path, key: str) -> None:
    with pytest.raises(InvalidBlobKey):
        LocalBlobStore(tmp_path).put(key, b"x")
