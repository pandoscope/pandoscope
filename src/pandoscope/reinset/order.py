"""The waybill order schema (waybill#1): strict, validated wherever an order is read."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import jsonschema

from pandoscope.reinset.order_name import name_violations
from pandoscope.reinset.order_ref import FileAtRef, OrderRefError, files_at, read_at

SCHEMA_PATH = Path(__file__).parent / "schemas" / "order.json"
ROLES: tuple[str, ...] = tuple(
    json.loads(SCHEMA_PATH.read_text())["properties"]["role"]["enum"]
)


SHORTCODES = "shortcodes.json"
SHORTCODES_SCHEMA_PATH = Path(__file__).parent / "schemas" / SHORTCODES


class ShortcodeError(Exception):
    """The waybill's shortcodes file is missing or not a map of repository to code."""


def load_shortcodes(path: Path | FileAtRef) -> dict[str, str]:
    """
    Return the map of repository to shortcode from the waybill's ``shortcodes.json``.

    The file's shape is the schema's (``schemas/shortcodes.json``):
    the map itself, or the map under ``repos``,
    and keys that start with ``_``, such as ``_comment``, are not shortcodes.
    Each shortcode is returned as written.
    Raises ShortcodeError when the file is missing or is not JSON,
    when a key is written twice in one object of the file,
    when the file breaks the schema, naming each place it does,
    and when two shortcodes name one repository, naming both.
    """

    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        # A JSON parser keeps the last of two equal keys without a word.
        keys = [key for key, _ in pairs]
        twice = sorted({key for key in keys if keys.count(key) > 1})
        if twice:
            msg = f"the shortcodes file {path} writes a key twice: " + ", ".join(
                repr(key) for key in twice
            )
            raise ShortcodeError(msg)
        return dict(pairs)

    try:
        data = json.loads(path.read_text(), object_pairs_hook=unique)
    except (OSError, json.JSONDecodeError) as error:
        msg = f"cannot read the shortcodes file {path}: {error}"
        raise ShortcodeError(msg) from error
    schema = json.loads(SHORTCODES_SCHEMA_PATH.read_text())
    validator = jsonschema.Draft202012Validator(schema)
    broken = [
        f"{'/'.join(str(part) for part in error.path) or 'the file'}: {error.message}"
        for error in sorted(validator.iter_errors(data), key=lambda e: list(e.path))
    ]
    if broken:
        msg = (
            f"the shortcodes file {path} breaks the schema {SHORTCODES_SCHEMA_PATH}: "
            + "; ".join(broken)
        )
        raise ShortcodeError(msg)
    repos = data["repos"] if "repos" in data else data
    codes: dict[str, str] = {}
    for short, repo in repos.items():
        if short.startswith("_"):
            continue
        if repo in codes:
            msg = (
                f"the shortcodes file {path} gives {repo} two shortcodes: "
                f"{codes[repo]!r} and {short!r}"
            )
            raise ShortcodeError(msg)
        codes[repo] = short
    return codes


# Every file name that a shortcode map has carried. A second one in the
# waybill is a second source, which pandoscope#61 removed.
MAP_NAMES = (SHORTCODES, "repo-codes.json")


def find_shortcodes(waybill: Path, ref: str | None = None) -> Path | FileAtRef:
    """
    Return the waybill's one shortcodes file, ``<waybill>/shortcodes.json``.

    Without ``ref`` the file is the one in the waybill's tree.
    With ``ref`` it is the one that ``ref`` holds, whatever the tree holds.
    Raises ShortcodeError when that file is missing,
    when the file that ``ref`` holds is not UTF-8,
    and when the waybill holds a second map (see ``guard_one_map``):
    in its tree, or with ``ref`` among the files of ``ref``.
    """
    source = waybill / SHORTCODES
    if ref is None:
        if not source.is_file():
            msg = f"the waybill has no shortcodes file at {source}"
            raise ShortcodeError(msg)
        guard_one_map(waybill, source)
        return source
    try:
        files = files_at(waybill, ref)
        try:
            text = read_at(waybill, ref, SHORTCODES)
        except UnicodeDecodeError as error:
            # git's output is decoded as it is read.
            msg = f"the shortcodes file {source} on {ref} is not UTF-8: {error}"
            raise ShortcodeError(msg) from error
    except OrderRefError as error:
        msg = f"the waybill has no shortcodes file at {source} on {ref}: {error}"
        raise ShortcodeError(msg) from error
    guard_one_map(waybill, source, files)
    return FileAtRef(source, ref, text)


def guard_one_map(waybill: Path, source: Path, files: list[str] | None = None) -> None:
    """
    Raise ShortcodeError when ``waybill`` holds a shortcode map other than ``source``.

    A map is a ``shortcodes.json`` or a ``repo-codes.json`` anywhere outside ``.git``.
    It is sought in the waybill's tree,
    or among ``files``, paths relative to ``waybill``, when they are given.
    The error names every such file it found.
    """
    if files is None:
        files = [
            str(path.relative_to(waybill))
            for name in MAP_NAMES
            for path in waybill.rglob(name)
        ]
    second = sorted(
        file
        for file in files
        if Path(file).name in MAP_NAMES
        and ".git" not in Path(file).parts
        and (waybill / file).resolve() != source.resolve()
    )
    if second:
        msg = (
            f"the waybill {waybill} holds a second shortcode map beside "
            f"{source.name}: {', '.join(second)}; one map is the source (pandoscope#61)"
        )
        raise ShortcodeError(msg)


def validate_order(data: Any, name: str, shortcodes: Mapping[str, str]) -> list[str]:
    """
    Return every way ``data`` departs from the order schema, each naming its field.

    ``name`` is the order's file base name. The order's ``id`` must
    equal it: the Routine fires from the branch ``order/<name>``, so an
    id that disagrees would send the session after the wrong order.
    An order that fits the schema must also fit its role's name pattern
    (``order_name.py``), with the subject's repository looked up in
    ``shortcodes``. An empty list means the order is valid.
    """
    if not isinstance(data, dict):
        return ["the order is not a mapping"]
    schema = json.loads(SCHEMA_PATH.read_text())
    validator = jsonschema.Draft202012Validator(schema)
    violations: list[str] = []
    for error in sorted(validator.iter_errors(data), key=lambda e: list(e.path)):
        # DECISION:IFACE — the field is named `answers` (pandoscope#164 leaves
        # the name open): a fix order answers a review, and its value is the
        # review's order id, as `subject` names a ticket.
        if error.relative_schema_path[0] == "dependentSchemas":
            # The schema's rule on `answers` fails at `role` or `pass`;
            # the violation names the field that the rule is about.
            violation = (
                "answers: only an order with the role 'implementer' and the pass "
                "'fix' names the review it answers, and this order's role is "
                f"{data.get('role')!r} and its pass {data.get('pass')!r}"
            )
            if violation not in violations:
                violations.append(violation)
            continue
        field = "/".join(str(part) for part in error.path) or _field_of(error)
        violations.append(f"{field}: {error.message}")
    if data.get("id") != name:
        violations.append(f"id: {data.get('id')!r} must equal the file name {name!r}")
    if not violations:
        violations = name_violations(data, shortcodes)
    return violations


def _field_of(error: jsonschema.ValidationError) -> str:
    # A required-key or unknown-key error has no path.
    # Both name their key in the message,
    # so every violation still names its field.
    if error.validator in ("required", "additionalProperties"):
        quoted = [part for part in error.message.split("'") if part and " " not in part]
        if quoted:
            return str(quoted[0])
    return "order"
