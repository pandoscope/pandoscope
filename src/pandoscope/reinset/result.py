"""The waybill result schema (pandoscope#120): one for every worker role."""

from __future__ import annotations

from pathlib import Path
from typing import Any

SCHEMA_PATH = Path(__file__).parent / "schemas" / "result.json"


def validate_result(data: Any) -> list[str]:
    """
    Return every way ``data`` departs from the result schema, each naming its field.

    ``data`` is the parsed JSON of a result file, ``results/<order id>.json``.
    An empty list means the result is valid.
    """
    raise NotImplementedError
