"""The waybill result schema (pandoscope#120): one for every worker role."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import jsonschema
from referencing import Registry, Resource

from pandoscope.reinset.order import SCHEMA_PATH as ORDER_SCHEMA_PATH

SCHEMA_PATH = Path(__file__).parent / "schemas" / "result.json"

# DECISION:SCOPE — the schema learns that an order is a fix from the result's
# own `pass`: a complete implementer result with `pass: fix` requires
# `dispositions`. The driver writes no `pass` for an implementer today, so a
# fix result without `pass` passes without dispositions.
# DECISION:SCOPE — a disposition names its finding by its position in the
# findings the worker was given, counted from 0, as the waybill's
# disposition files do.
# DECISION:IFACE — `order_id`, `role` and the form of a ticket come from the
# order schema. An order id that the review driver's pattern allows and the
# order schema refuses, one that starts with `_` or `-`, fails here.


def validate_result(data: Any) -> list[str]:
    """
    Return every way ``data`` departs from the result schema, each naming its field.

    ``data`` is the parsed JSON of a result file, ``results/<order id>.json``.
    The schema takes the order's id, its role and the form of a ticket
    from the order schema, ``schemas/order.json``.
    Each violation reads ``<field>: <message>``;
    the field is the path into the result, joined by ``/``,
    and for a missing field it ends in that field's name.
    A result that is no JSON object gives the one violation
    ``result: the result is not a JSON object``.
    An empty list means the result is valid.
    """
    if not isinstance(data, dict):
        return ["result: the result is not a JSON object"]
    schema = json.loads(SCHEMA_PATH.read_text())
    order_schema = json.loads(ORDER_SCHEMA_PATH.read_text())
    registry: Registry[Any] = Registry().with_resource(
        order_schema["$id"], Resource.from_contents(order_schema)
    )
    validator = jsonschema.Draft202012Validator(schema, registry=registry)
    errors = sorted(validator.iter_errors(data), key=lambda e: list(map(str, e.path)))
    return [f"{_field_of(error)}: {error.message}" for error in errors]


def _field_of(error: jsonschema.ValidationError) -> str:
    # A missing field's error stands at the object that lacks it;
    # its message is "'<field>' is a required property".
    parts = [str(part) for part in error.path]
    if error.validator == "required":
        parts.append(error.message.split("'")[1])
    return "/".join(parts) or "result"


def add_result_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """
    Add ``pandoscope result check`` to the CLI's ``subparsers``.

    The command takes one or more result files, ``results/<name>.json``;
    ``run_result_check`` runs it.
    """
    result_parser = subparsers.add_parser(
        "result", help="the results of waybill orders (pandoscope#120)"
    )
    result_sub = result_parser.add_subparsers(dest="result_command", required=True)
    result_check = result_sub.add_parser(
        "check", help="validate result files against the result schema"
    )
    result_check.add_argument("files", nargs="+", help="results/<name>.json files")
    result_end = result_sub.add_parser(
        "end",
        help="end the result of the implementer order that fired the session",
    )
    result_end.add_argument(
        "--session-root",
        default=None,
        help="directory holding the session's clones (default: $SESSION_ROOT, else .)",
    )


def run_result_check(files: list[str]) -> int:
    """
    Validate each result file. Print every violation. Return 1 when any file fails.

    Each file is ``<waybill>/results/<order id>.json``,
    checked against the result schema alone (``validate_result``).
    Prints ``<file>: ok`` for a file that passes,
    ``<file>: <field>: <message>`` for each violation,
    and ``<file>: cannot check: <error>`` for a file that cannot be read
    or is not JSON.
    """
    failed = 0
    for name in files:
        path = Path(name)
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError) as error:
            print(f"{path}: cannot check: {error}")
            failed += 1
            continue
        violations = validate_result(data)
        if violations:
            failed += 1
            for violation in violations:
                print(f"{path}: {violation}")
        else:
            print(f"{path}: ok")
    return 1 if failed else 0


def run_result_end(session_root: str | None) -> int:
    """Stub: end the result of the implementer order that fired the session."""
    raise NotImplementedError
