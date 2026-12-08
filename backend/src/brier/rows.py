"""Field access shared by the point-in-time selectors.

Rows are mappings today (test fixtures, DB result rows). Attribute access is accepted too so
typed row objects introduced later can be passed without changing the selectors.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def field(row: Any, name: str) -> Any:
    if isinstance(row, Mapping):
        return row[name]
    return getattr(row, name)
