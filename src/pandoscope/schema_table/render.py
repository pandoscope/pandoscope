"""Render a JSON schema's fields as markdown tables (pandoscope#131)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HEADER = ["| Field | Required | Description |", "| --- | --- | --- |"]


class SchemaTableError(Exception):
    """A doc or a schema the command cannot render; the message names where."""


@dataclass(frozen=True)
class _Node:
    """A schema object, with the file and the document its `$ref`s resolve in."""

    schema: dict[str, Any]
    file: Path
    document: dict[str, Any]


def render_tables(schema_path: Path, level: int) -> str:
    """
    Return the markdown tables of the fields of the schema at ``schema_path``.

    The first table holds the schema's top-level fields, one row per field:
    its name, whether it is required, and its ``description``.
    A field whose value is an object with ``properties``,
    or a list of such objects, gets a table of its own under a heading
    of ``level`` hashes, and the field's name in the parent's row links to it.
    Raises SchemaTableError naming the schema and the field
    for a field without a description, a ``$ref`` that resolves to nothing,
    or a schema with no ``properties``.
    """
    document = _load(schema_path)
    root = _Node(document, schema_path, document)
    if not isinstance(document.get("properties"), dict):
        msg = f"{schema_path}: the schema has no properties to tabulate"
        raise SchemaTableError(msg)
    blocks: list[str] = []
    _render_object(root, [], "#" * level, blocks, frozenset())
    return "\n\n".join(blocks)


def _render_object(
    node: _Node,
    path: list[str],
    hashes: str,
    blocks: list[str],
    ancestors: frozenset[int],
) -> None:
    # Appends the object's table to `blocks`, then the table of each nested
    # object in field order, so a parent's table stands before its children's.
    # DECISION:IFACE — the required column reads the object's own `required`
    # list; a field that an `if`/`then` requires reads `no`.
    required = node.schema.get("required", [])
    rows = list(HEADER)
    nested: list[tuple[list[str], _Node]] = []
    for name, field in node.schema["properties"].items():
        field_path = [*path, name]
        target, description = _resolve(_Node(field, node.file, node.document))
        if description is None:
            # DECISION:SCOPE — a field without a description fails rather than
            # rendering an empty cell: an empty cell hides the gap the table
            # exists to show.
            dotted = ".".join(field_path)
            msg = f"{node.file}: the field {dotted} has no description"
            raise SchemaTableError(msg)
        cell = f"`{name}`"
        child = _nested_object(target)
        if child is not None:
            cell = f"[`{name}`](#{_anchor(_heading(field_path, node.file))})"
            nested.append((field_path, child))
        flag = "yes" if name in required else "no"
        rows.append(f"| {cell} | {flag} | {_cell(description)} |")
    blocks.append("\n".join(rows))
    for field_path, child in nested:
        if id(child.schema) in ancestors:
            msg = f"{node.file}: the field {'.'.join(field_path)} nests itself"
            raise SchemaTableError(msg)
        blocks.append(f"{hashes} {_heading(field_path, node.file)}")
        inner = ancestors | {id(node.schema)}
        _render_object(child, field_path, hashes, blocks, inner)


def _heading(path: list[str], file: Path) -> str:
    # DECISION:IFACE — a nested table's heading names the field's path and the
    # schema's file, so two schemas in one doc that share a field name give two
    # headings, and two anchors.
    return f"`{'.'.join(path)}` in `{file.name}`"


def _anchor(heading: str) -> str:
    # The fragment GitHub and markdownlint's MD051 derive from a heading:
    # lowercase, punctuation but `-` and `_` dropped, spaces as hyphens.
    kept = re.sub(r"[^\w\- ]", "", heading.lower())
    return kept.replace(" ", "-")


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _nested_object(node: _Node) -> _Node | None:
    # An object with properties, or a list whose items are one.
    if isinstance(node.schema.get("properties"), dict):
        return node
    items = node.schema.get("items")
    if not isinstance(items, dict):
        return None
    target, _ = _resolve(_Node(items, node.file, node.document))
    if isinstance(target.schema.get("properties"), dict):
        return target
    return None


def _resolve(node: _Node) -> tuple[_Node, str | None]:
    """
    Follow ``node``'s ``$ref`` chain to the schema it ends at.

    Returns that schema's node and the first ``description`` met on the way,
    the field's own before its target's; None when there is none.
    A ``$ref`` is ``<file>#<pointer>``, the file relative to the referring
    schema's file and empty for the same file.
    Raises SchemaTableError naming the ``$ref`` when its file or its pointer
    holds nothing, or when the chain loops.
    """
    description = node.schema.get("description")
    seen: set[tuple[Path, str]] = set()
    while "$ref" in node.schema:
        ref = node.schema["$ref"]
        file_part, _, pointer = ref.partition("#")
        file = node.file.parent / file_part if file_part else node.file
        if (file, pointer) in seen:
            msg = f"{node.file}: the $ref {ref} loops"
            raise SchemaTableError(msg)
        seen.add((file, pointer))
        document = _load(file) if file_part else node.document
        node = _Node(_pointer(document, pointer, ref, node.file), file, document)
        if description is None:
            description = node.schema.get("description")
    return node, description


def _pointer(document: dict[str, Any], pointer: str, ref: str, file: Path) -> Any:
    target: Any = document
    for part in [p for p in pointer.split("/") if p]:
        key = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(target, dict) or key not in target:
            msg = f"{file}: the $ref {ref} points at nothing"
            raise SchemaTableError(msg)
        target = target[key]
    return target


def _load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        msg = f"no schema at {path}"
        raise SchemaTableError(msg)
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        msg = f"{path}: the schema is not a JSON object"
        raise SchemaTableError(msg)
    return data
