import founding.core.knowledge.models
import founding.harness.agents
import founding.harness.conversations  # noqa: F401
from founding.core.db import Base

UNSCOPED_TABLES = {"orgs"}


def test_every_table_except_orgs_carries_org_id() -> None:
    missing = [
        name
        for name, table in Base.metadata.tables.items()
        if name not in UNSCOPED_TABLES and "org_id" not in table.columns
    ]
    assert Base.metadata.tables.keys() > UNSCOPED_TABLES
    assert missing == []
