from founding.harness.builtin import register_builtins
from founding.harness.catalog import Catalog


def build_catalog() -> Catalog:
    catalog = Catalog()
    register_builtins(catalog)
    return catalog
