"""Find the schema-table markers in a doc; regenerate their tables (pandoscope#131)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Regeneration:
    """
    A doc as the command would write it.

    ``text`` is the whole doc with every table regenerated.
    ``stale`` names, in doc order, the schema of each marker pair
    whose table differs from what ``text`` holds there.
    """

    text: str
    stale: list[str]


def regenerate(doc: Path) -> Regeneration:
    """
    Regenerate every table between a pair of markers in ``doc``.

    Reads ``doc``; writes nothing.
    Raises SchemaTableError naming the doc and the marker's line
    for a marker without its partner, a marker inside another pair,
    or a marker that names a missing schema.
    """
    raise NotImplementedError
