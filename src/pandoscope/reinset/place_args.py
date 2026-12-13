"""The flags of ``pandoscope order place``: one per field of the order schema."""

from __future__ import annotations

import argparse
import json
from typing import Any

from pandoscope.reinset.order import SCHEMA_PATH

# The field that `order place` computes, and that no flag gives.
COMPUTED = ("id",)


def _schema() -> dict[str, Any]:
    schema: dict[str, Any] = json.loads(SCHEMA_PATH.read_text())
    return schema


def add_place_parser(
    order_sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> argparse.ArgumentParser:
    """
    Add ``order place``, with a flag for each order field but ``id``.

    The flags come from the order schema, so a field the schema gains is a flag,
    and a flag the schema does not know is refused.
    A list field takes one or more values, and may be given more than once.
    A map field takes ``KEY=VALUE`` entries the same way.
    A field with a fixed set of values takes one of them.
    A field the schema requires is a required flag, but for a list,
    which is empty when its flag is not given.
    Returns the subcommand's parser.
    Raises ValueError when the schema has a field of a type no flag can give.
    """
    parser = order_sub.add_parser(
        "place",
        help="place a waybill order: compute its name, check it,"
        " push its branch and open its pull request",
    )
    parser.add_argument(
        "--waybill", required=True, help="the clone of the waybill repository"
    )
    parser.add_argument(
        "--step",
        type=_step,
        default=1,
        help="the order's position in its chain, a whole number from 1 (default 1);"
        " a repeat run takes its letter from the remote's order branches",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the name and the order file, and stop after the check",
    )
    schema = _schema()
    required = set(schema["required"])
    # DECISION: every field of the schema but the id is a flag, `result` too,
    # which the waybill does not use: the ticket's spec accepts every field the
    # schema knows, and a flag list of its own would drift from the schema.
    for field, rule in schema["properties"].items():
        if field in COMPUTED:
            continue
        flag = f"--{field.replace('_', '-')}"
        kind = rule.get("type", "string")
        if kind == "array":
            parser.add_argument(
                flag,
                dest=field,
                nargs="+",
                action="extend",
                default=[] if field in required else None,
                metavar="VALUE",
                help=f"the order's {field} (one or more)",
            )
        elif kind == "object":
            parser.add_argument(
                flag,
                dest=field,
                nargs="+",
                action="extend",
                metavar="KEY=VALUE",
                help=f"the order's {field} (one or more)",
            )
        elif kind == "string":
            parser.add_argument(
                flag,
                dest=field,
                required=field in required,
                choices=rule.get("enum"),
                help=f"the order's {field}",
            )
        else:
            msg = (
                f"the order schema {SCHEMA_PATH} gives the field {field!r} "
                f"the type {kind!r}, which no flag of order place can give"
            )
            raise ValueError(msg)
    return parser


def _step(text: str) -> int:
    """
    Return the step that ``--step`` gives, a whole number from 1.

    Raises argparse.ArgumentTypeError for anything else, a letter too:
    the command gives the repeat letter, and the placer cannot.
    """
    if not (text.isascii() and text.isdigit()) or int(text) < 1:
        msg = f"takes a whole number from 1, and got {text!r}"
        raise argparse.ArgumentTypeError(msg)
    return int(text)


def fields_from_args(args: argparse.Namespace) -> dict[str, Any]:
    """
    Return the order's fields from the parsed flags of ``order place``.

    The fields stand in the schema's order.
    A field whose optional flag was not given is left out.
    Raises ValueError when a map entry is not ``KEY=VALUE``.
    """
    fields: dict[str, Any] = {}
    for field, rule in _schema()["properties"].items():
        if field in COMPUTED:
            continue
        value = getattr(args, field)
        if value is None:
            continue
        if rule.get("type") == "object":
            value = _entries(field, value)
        fields[field] = value
    return fields


def _entries(field: str, pairs: list[str]) -> dict[str, str]:
    """Return the map that the ``KEY=VALUE`` entries ``pairs`` of ``field`` give."""
    entries: dict[str, str] = {}
    for pair in pairs:
        key, equals, value = pair.partition("=")
        if not equals:
            msg = f"--{field.replace('_', '-')} takes KEY=VALUE, and got {pair!r}"
            raise ValueError(msg)
        entries[key] = value
    return entries
