"""Commit a result on its order's branch and push it (pandoscope#168)."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def push_result(waybill: Path, order_id: str, result: dict[str, Any]) -> str | None:
    """Stub: commit ``result`` on origin's ``order/<order_id>`` and push it."""
    raise NotImplementedError
