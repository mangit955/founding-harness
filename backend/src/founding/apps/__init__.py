"""Reference apps built on the harness. `build_catalog` is where each app adds its Tools and Skills.

Slice 1 ships only the harness built-ins; the SDR app adds its sales Tools in slice 3.
"""

from founding.harness.builtin import register_builtins
from founding.harness.catalog import Catalog


def build_catalog() -> Catalog:
    catalog = Catalog()
    register_builtins(catalog)
    return catalog
