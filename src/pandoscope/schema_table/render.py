"""Render a JSON schema's fields as markdown tables (pandoscope#131)."""

from __future__ import annotations

from pathlib import Path


class SchemaTableError(Exception):
    """A doc or a schema the command cannot render; the message names where."""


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
    raise NotImplementedError
