"""Order name patterns: the name says what the order is (pandoscope#57)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

# DECISION: one pattern per role, in this table and nowhere else.
# The review pattern is ruled (waybill decisions 98 to 100),
# and every name carries its pass (decision 109).
# Each Routine picks its orders by branch name,
# so the model tier stands as a part of its own in every pattern.
# DECISION: an underscore separates the parts, and a hyphen stands only
# inside a part (decision 155, question 34): the name alone tells the pass
# `prose-opus` from the pass `prose` on the tier `opus`, with no list of tiers.
SEPARATOR = "_"
PATTERNS: dict[str, str] = {
    "reviewer": "review_<pass>_<model_tier>_<code><n>_<step>",
    "implementer": "implement_<pass>_<model_tier>_<code><n>_<step>",
}
# The literal word that opens each pattern, and the role it belongs to.
ROLE_OF_WORD = {
    pattern.split(SEPARATOR, 1)[0]: role for role, pattern in PATTERNS.items()
}
# The separators of a pattern: an underscore outside a token's angle brackets,
# so `<model_tier>` stays one token.
_PATTERN_SEPARATOR = re.compile(rf"{SEPARATOR}(?![^<]*>)")
# The step counts from 1; a repeat run of a step takes b, c and so on.
STEP = re.compile(r"[1-9][0-9]*[b-z]?")
_SUBJECT = re.compile(r"^(?P<repo>[^#]+)#(?P<n>\d+)$")


def name_pattern(role: str) -> str:
    """Return the name pattern of ``role``'s orders; the schema lists these roles."""
    return PATTERNS[role]


def name_violations(
    data: Mapping[str, Any], shortcodes: Mapping[str, str]
) -> list[str]:
    """
    Return how the order's ``id`` departs from its role's name pattern.

    ``data`` must already validate against the order schema.
    ``shortcodes`` maps a repository to its shortcode,
    as the waybill's ``shortcodes.json`` does.
    Returns a ``subject`` violation when the subject's repository has no
    shortcode, whatever the role,
    a role part violation when the name begins with the word of another role,
    whatever the order's role,
    a separator violation when a hyphen follows the role's word,
    and otherwise one violation that names the first part of the name that is off.
    The order's ``answers``, when it has one, must fit the reviewer's pattern
    with the order's own subject part: a fix answers a review of its pull request.
    Returns one violation of ``answers`` when it does not.
    Returns an empty list when the name fits.
    """
    subject = _SUBJECT.match(data["subject"])
    assert subject is not None  # noqa: S101 — the schema pins the pattern
    code = shortcodes.get(subject["repo"])
    if code is None:
        return [
            f"subject: {subject['repo']!r} has no shortcode in shortcodes.json, "
            "and every order needs one"
        ]
    part = f"{code}{subject['n']}"
    return _id_violations(data, part) + _answers_violations(data, part)


# DECISION:SCOPE — the review that a fix answers is a review of the fix's own
# subject: both orders of a chain carry the pull request's part, as
# `review_spec-fidelity_opus_pando132_3` and `implement_fix_opus_pando132_4`.
# An `answers` with another subject part is refused as a slip of the placer.
# The pass and the tier of the review take their form from the order schema.
_FIELDS = json.loads((Path(__file__).parent / "schemas" / "order.json").read_text())[
    "properties"
]
_REVIEW_PASS = re.compile(_FIELDS["pass"]["pattern"])
_REVIEW_TIER = re.compile(_FIELDS["model_tier"]["pattern"])


def _answers_violations(data: Mapping[str, Any], part: str) -> list[str]:
    """Return a violation when ``answers`` names no review of the subject ``part``."""
    if "answers" not in data:
        return []
    named = str(data["answers"])
    pattern = name_pattern("reviewer").replace("<code><n>", part)
    word = pattern.split(SEPARATOR, 1)[0]
    parts = named.split(SEPARATOR)
    fits = (
        len(parts) == len(_PATTERN_SEPARATOR.split(pattern))
        and parts[0] == word
        and _REVIEW_PASS.search(parts[1]) is not None
        and _REVIEW_TIER.search(parts[2]) is not None
        and parts[3] == part
        and STEP.fullmatch(parts[4]) is not None
    )
    if fits:
        return []
    return [
        f"answers: {named!r} is no review order of {data['subject']}: "
        f"the name of the review a fix answers reads {pattern}"
    ]


def _id_violations(data: Mapping[str, Any], part: str) -> list[str]:
    """Return how the order's ``id`` departs from its role's name pattern."""
    name = str(data["id"])
    word = name.split(SEPARATOR, 1)[0]
    owner = ROLE_OF_WORD.get(word)
    if owner is not None and owner != data["role"]:
        # A name that begins with a role's word reads as that role's order,
        # whatever role the order names (pandoscope#59, part D case 3).
        return [
            f"id: {name!r} begins with {word!r}, the role part of the name "
            f"of an order with the role {owner!r}, and the order's role is "
            f"{data['role']!r}"
        ]
    pattern = name_pattern(data["role"])
    values = {
        "pass": data["pass"],
        "model_tier": data["model_tier"],
        "subject": part,
    }
    parts = name.split(SEPARATOR)
    tokens = _PATTERN_SEPARATOR.split(pattern)
    for at, token in enumerate(tokens):
        part, text = _part(token, values)
        # The name from this part on; an extra part, as the old `_r2`
        # (part D case 2), shows in the part it stands in.
        rest = SEPARATOR.join(parts[at:])
        if part == "role" and parts[0].startswith(f"{text}-"):
            # The old form with a hyphen between all parts: the role word
            # is right and the separator is off.
            return [
                f"id: {name!r} is off the pattern {pattern} of a {data['role']} "
                f"order: an underscore separates the parts of the name, "
                f"and a hyphen follows the role part {text!r}"
            ]
        if part == "step":
            if len(parts) == len(tokens) and STEP.fullmatch(rest):
                return []
            value = "a number from 1, with b, c and so on for a repeat run"
        elif at < len(parts) and parts[at] == text:
            continue
        else:
            value = repr(text)
        return [
            f"id: {name!r} is off the pattern {pattern} of a {data['role']} order: "
            f"the {part} part must be {value}, and the name reads {rest!r} there"
        ]
    return []


def _part(token: str, values: Mapping[str, Any]) -> tuple[str, str]:
    """Return the field a pattern token stands for, and the text it must read."""
    if token == "<step>":  # noqa: S105 — a pattern token, not a secret
        return "step", ""
    if token == "<code><n>":  # noqa: S105 — a pattern token
        return "subject", str(values["subject"])
    if token.startswith("<"):
        field = token.strip("<>")
        return field, str(values[field])
    # The literal word that opens the name stands for the role.
    return "role", token


def order_name(
    data: Mapping[str, Any], shortcodes: Mapping[str, str], step: str
) -> str:
    """
    Return the name of an order with ``data``'s fields at ``step``.

    ``data`` holds the role, the pass, the model tier and the subject;
    its ``id`` is not read.
    ``shortcodes`` maps a repository to its shortcode.
    ``step`` is the text of the step part, as ``3`` or ``3b``.
    The name follows the role's pattern in ``PATTERNS``,
    part by part as ``name_violations`` reads it.
    Raises KeyError when the role has no pattern.
    """
    raise NotImplementedError


def step_of(
    name: str, data: Mapping[str, Any], shortcodes: Mapping[str, str]
) -> int | None:
    """
    Return the step number of the order name ``name``, without its letter.

    Returns None when ``name`` is not the name of an order
    with ``data``'s role, pass, model tier and subject at some step.
    """
    raise NotImplementedError
