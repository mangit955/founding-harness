import importlib
import pkgutil

import founding
from founding.core.db import Base

UNSCOPED_TABLES = {"orgs"}
SKIPPED_PACKAGES = ("founding.migrations",)


def _import_every_module() -> None:
    for module in pkgutil.walk_packages(founding.__path__, "founding."):
        if not module.name.startswith(SKIPPED_PACKAGES):
            importlib.import_module(module.name)


def test_every_table_except_orgs_carries_org_id() -> None:
    _import_every_module()
    missing = [
        name
        for name, table in Base.metadata.tables.items()
        if name not in UNSCOPED_TABLES and "org_id" not in table.columns
    ]
    assert {"agents", "conversations", "knowledge_sources"} <= Base.metadata.tables.keys()
    assert missing == []
