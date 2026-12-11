"""Find the schema-table markers in a doc; regenerate their tables (pandoscope#131)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from pandoscope.schema_table.render import SchemaTableError, render_tables

# DECISION:IFACE — a marker is a whole line, and the schema's path in it is
# relative to the doc, as a markdown link is: the doc renders the same from any
# working directory and in any repository.
BEGIN = re.compile(r"^<!-- schema-table: (\S+) -->$")
END = re.compile(r"^<!-- /schema-table: (\S+) -->$")
HEADING = re.compile(r"^(#{1,6})\s")
FENCE = re.compile(r"^(```|~~~)")
NOTE = (
    "<!-- Generated from the schema by `pandoscope schema table`:"
    " edit the schema and rerun it, not this table. -->"
)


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


@dataclass(frozen=True)
class _Pair:
    """A marker pair: the schema it names, its two lines, the heading level."""

    schema: str
    begin: int
    end: int
    level: int


def regenerate(doc: Path) -> Regeneration:
    """
    Regenerate every table between a pair of markers in ``doc``.

    Reads ``doc``; writes nothing.
    Raises SchemaTableError naming the doc and the marker's line
    for a marker without its partner, a marker inside another pair,
    or a marker that names a missing schema.
    """
    lines = doc.read_text().splitlines(keepends=True)
    pairs = _pairs(doc, lines)
    stale: list[str] = []
    # From the last pair to the first, so each pair's line numbers still hold.
    for pair in reversed(pairs):
        schema_path = doc.parent / pair.schema
        if not schema_path.is_file():
            msg = (
                f"{doc}:{pair.begin + 1}: the marker names the schema {pair.schema},"
                f" and there is no file at {schema_path}"
            )
            raise SchemaTableError(msg)
        # A nested table's heading stands one level below the doc's heading.
        body = render_tables(schema_path, min(pair.level + 1, 6))
        inner = f"\n{NOTE}\n\n{body}\n\n".splitlines(keepends=True)
        if lines[pair.begin + 1 : pair.end] != inner:
            stale.insert(0, pair.schema)
            lines[pair.begin + 1 : pair.end] = inner
    return Regeneration("".join(lines), stale)


def _pairs(doc: Path, lines: list[str]) -> list[_Pair]:
    # Markers and headings inside a code fence are text, and so are the
    # headings a pair holds: they are the command's own output.
    pairs: list[_Pair] = []
    level = 1
    fenced = False
    opened: tuple[str, int, int] | None = None
    for index, raw in enumerate(lines):
        line = raw.rstrip("\n")
        if FENCE.match(line):
            fenced = not fenced
        if fenced:
            continue
        begin = BEGIN.match(line)
        end = END.match(line)
        heading = HEADING.match(line)
        if begin and opened:
            msg = (
                f"{doc}:{index + 1}: a marker inside the pair"
                f" opened at line {opened[1] + 1}"
            )
            raise SchemaTableError(msg)
        if begin:
            opened = (begin.group(1), index, level)
        elif end and opened is None:
            msg = f"{doc}:{index + 1}: an end marker without its begin marker"
            raise SchemaTableError(msg)
        elif end and opened and end.group(1) != opened[0]:
            msg = (
                f"{doc}:{index + 1}: the end marker names {end.group(1)},"
                f" and the pair opened at line {opened[1] + 1} names {opened[0]}"
            )
            raise SchemaTableError(msg)
        elif end and opened:
            pairs.append(_Pair(opened[0], opened[1], index, opened[2]))
            opened = None
        elif heading and opened is None:
            level = len(heading.group(1))
    if opened:
        msg = f"{doc}:{opened[1] + 1}: the marker for {opened[0]} has no end marker"
        raise SchemaTableError(msg)
    return pairs
