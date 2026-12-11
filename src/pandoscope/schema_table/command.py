"""The CLI of ``pandoscope schema table`` (pandoscope#131)."""

from __future__ import annotations

import argparse
from pathlib import Path

from pandoscope.schema_table.doc import regenerate
from pandoscope.schema_table.render import SchemaTableError


def add_schema_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``pandoscope schema table`` to the CLI's ``subparsers``."""
    schema_parser = subparsers.add_parser(
        "schema", help="JSON schemas in docs (pandoscope#131)"
    )
    schema_sub = schema_parser.add_subparsers(dest="schema_command", required=True)
    table = schema_sub.add_parser(
        "table",
        help="write each schema's fields as tables between the doc's markers",
    )
    table.add_argument("docs", nargs="+", help="markdown files that hold markers")
    table.add_argument(
        "--check",
        action="store_true",
        help="write nothing; exit 1 when a table differs from what it would write",
    )
    table.set_defaults(
        handler=lambda args: run_schema_table(args.docs, check=args.check)
    )


def run_schema_table(docs: list[str], *, check: bool) -> int:
    """
    Regenerate the tables of each doc, or with ``check`` only compare them.

    Returns 0 when every doc is current or was written,
    1 under ``check`` when a table is not current,
    and 2 when a doc cannot be regenerated.
    Prints ``<doc>: ok`` for a doc whose tables are current;
    ``<doc>: wrote <schema>, ...`` for a doc it wrote;
    under ``check``, ``<doc>: the table of <schema> is not current ...``
    for each stale table;
    and ``error: <doc>:<line>: <message>`` for a doc it cannot regenerate,
    or ``error: <schema>: <message>`` when the fault is in the schema.
    A doc that cannot be read raises OSError.
    """
    failed = False
    broken = False
    for name in docs:
        path = Path(name)
        try:
            regeneration = regenerate(path)
        except SchemaTableError as error:
            print(f"error: {error}")
            broken = True
            continue
        if not regeneration.stale:
            print(f"{path}: ok")
        elif check:
            failed = True
            for schema in regeneration.stale:
                print(
                    f"{path}: the table of {schema} is not current;"
                    f" run `pandoscope schema table {path}`"
                )
        else:
            path.write_text(regeneration.text)
            print(f"{path}: wrote {', '.join(regeneration.stale)}")
    if broken:
        return 2
    return 1 if failed else 0
