"""The name of an order from its fields, by the rule of `order check` (#27)."""

from __future__ import annotations

import pytest

from pandoscope.reinset.order import ROLES, validate_order
from pandoscope.reinset.order_name import order_name, repeat_step, step_of

SHORTCODES = {"pandoscope/pandoscope": "pando", "pandoscope/skills": "sk"}
FIELDS = {
    "role": "implementer",
    "pass": "build",
    "model_tier": "opus",
    "subject": "pandoscope/pandoscope#27",
    "tickets": ["pandoscope/pandoscope#27"],
}


def test_an_implementer_order_s_name_follows_its_pattern() -> None:
    assert order_name(FIELDS, SHORTCODES, "3") == "implement_build_opus_pando27_3"


@pytest.mark.parametrize("role", ROLES)
def test_the_computed_name_passes_the_order_check_for_every_role(role: str) -> None:
    fields = {**FIELDS, "role": role, "pass": "spec-fidelity"}
    for step in ("1", "12", "2b"):
        name = order_name(fields, SHORTCODES, step)
        assert validate_order({"id": name, **fields}, name, SHORTCODES) == []


def test_a_name_of_the_same_order_gives_its_step_with_the_letter() -> None:
    assert step_of("implement_build_opus_pando27_2", FIELDS, SHORTCODES) == "2"
    assert step_of("implement_build_opus_pando27_14b", FIELDS, SHORTCODES) == "14b"


@pytest.mark.parametrize(
    ("step", "taken", "expected"),
    [
        (1, [], "1"),
        (3, ["1", "2", "2b", "4"], "3"),
        (2, ["2"], "2b"),
        (2, ["2", "2b"], "2c"),
        (2, ["2b"], "2c"),
        (2, ["2", "2d", "12", "12e"], "2e"),
        (1, ["12", "12b", "11"], "1"),
    ],
)
def test_the_repeat_letter_follows_the_highest_taken_at_the_step(
    step: int, taken: list[str], expected: str
) -> None:
    assert repeat_step(step, taken) == expected


def test_a_step_with_every_letter_taken_raises() -> None:
    with pytest.raises(ValueError, match="2z"):
        repeat_step(2, ["2", "2z"])


@pytest.mark.parametrize("step", [0, -3])
def test_a_step_below_1_raises(step: int) -> None:
    with pytest.raises(ValueError, match="step"):
        repeat_step(step, [])


@pytest.mark.parametrize(
    "name",
    [
        "implement_build_sonnet_pando27_2",
        "implement_fix_opus_pando27_2",
        "implement_build_opus_pando270_2",
        "implement_build_opus_sk27_2",
        "review_build_opus_pando27_2",
        "implement_build_opus_pando27_x",
        "implement_build_opus_pando27_2_3",
        "implement-build-opus-pando27-2",
    ],
)
def test_a_name_of_another_order_gives_no_step(name: str) -> None:
    assert step_of(name, FIELDS, SHORTCODES) is None
