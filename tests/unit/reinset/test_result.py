from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from pandoscope.reinset.result import SCHEMA_PATH, validate_result

# The review driver's schema as pandoscope/skills holds it at bf35ed7
# (original/thread-ledger/review/findings.schema.json), the commit that
# merged pandoscope/skills#319. A reviewer result that passes it today
# must pass the result schema once the fields of every result are added.
DRIVER_SCHEMA = json.loads(
    (
        Path(__file__).parent / "fixtures" / "review-driver-findings.schema.json"
    ).read_text()
)

SESSION_ID = "session_01Rat4teS4Q263fYtWVL1Pix"
# The start file as the driver of pandoscope/skills#319 writes it
# (original/thread-ledger/order/start.mjs, `startRecord`).
START: dict[str, Any] = {
    "order_id": "implement_build_opus_pando120_2",
    "role": "implementer",
    "session_id": SESSION_ID,
    "checkouts": [
        {
            "repository": "pandoscope/pandoscope",
            "commit": "ece2d72a3c4a2b3f0f56d71b1b1d1ea6c8a6bd10",
        },
        {
            "repository": "pandoscope/waybill",
            "commit": "0ffe517e73008929cea4d1588530295dc446e6fa",
        },
    ],
    "state": "incomplete",
}
FINDING: dict[str, Any] = {
    "file": "src/pandoscope/reinset/profiles/implementer.yml",
    "line": 22,
    "rule": "The composed instructions of both paths state every rule once.",
    "input": "An implementer order whose worker meets a defect outside its ticket.",
    "finding_basis": "judged",
    "confidence": 55,
    "finding": "The profile swaps two rules for a rule the ticket does not ask.",
}
# Reviewer results as the driver's schema accepts them today:
# a result of pandoscope/waybill (review_spec-fidelity_sonnet_pando64_12),
# one with no findings, an order id with the hyphens of an older order,
# a model tier with a hyphen and a short head.
DRIVER_RESULTS: list[dict[str, Any]] = [
    {
        "order_id": "review_spec-fidelity_sonnet_pando64_12",
        "pr": "pandoscope/pandoscope#64",
        "head": "3d7e1273e65b4270f058efb4f7e9f1502827f2e8",
        "pass": "spec-fidelity",
        "model_tier": "sonnet",
        "findings": [FINDING],
    },
    {
        "order_id": "review-spec-fidelity-opus-5-5-pr36",
        "pr": "pandoscope/pandoscope#36",
        "head": "3d7e127",
        "pass": "spec-fidelity",
        "model_tier": "opus-5-5",
        "findings": [],
    },
]
EVERY_RESULT_DONE = {"tickets_read": ["pandoscope/pandoscope#64"], "discoveries": []}


def reviewer_result(**changes: Any) -> dict[str, Any]:
    """A complete reviewer result: a driver result with the fields of every result."""
    result = {
        **copy.deepcopy(DRIVER_RESULTS[0]),
        **{key: value for key, value in START.items() if key != "order_id"},
        "role": "reviewer",
        "state": "complete",
        **copy.deepcopy(EVERY_RESULT_DONE),
    }
    result.update(changes)
    return result


def fix_result(dispositions: list[dict[str, Any]]) -> dict[str, Any]:
    """A complete implementer result on an order with ``pass: fix``."""
    return {
        **copy.deepcopy(START),
        "order_id": "implement_fix_opus_pando120_3",
        "pass": "fix",
        "state": "complete",
        **copy.deepcopy(EVERY_RESULT_DONE),
        "dispositions": dispositions,
    }


def fields(violations: list[str]) -> list[str]:
    """The field each violation names: the text before its first colon."""
    return [violation.split(":", 1)[0] for violation in violations]


@pytest.mark.xfail(strict=True)
def test_the_start_file_of_the_driver_passes() -> None:
    assert validate_result(START) == []


@pytest.mark.xfail(strict=True)
def test_a_start_file_with_the_sessions_link_passes() -> None:
    # pandoscope/skills#319 names the link among the start fields;
    # the driver it merged writes none.
    start = {**START, "session_url": f"https://claude.ai/code/{SESSION_ID}"}
    assert validate_result(start) == []


@pytest.mark.xfail(strict=True)
def test_a_sessions_link_that_is_no_link_to_the_session_fails() -> None:
    start = {**START, "session_url": "https://example.com/x"}
    assert fields(validate_result(start)) == ["session_url"]


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize(
    "field", ["order_id", "role", "session_id", "checkouts", "state"]
)
def test_a_start_file_without_a_start_field_fails_naming_it(field: str) -> None:
    start = {key: value for key, value in START.items() if key != field}
    violations = validate_result(start)
    assert fields(violations) == [field]
    assert f"'{field}' is a required property" in violations[0]


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("session_id", "cse_01Rat4teS4Q263fYtWVL1Pix"),
        ("role", "orchestrator"),
        ("order_id", "Implement Build"),
    ],
)
def test_a_start_field_out_of_form_fails_naming_it(field: str, value: str) -> None:
    assert fields(validate_result({**START, field: value})) == [field]


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("state", ["done", "", "Complete"])
def test_a_state_outside_the_four_fails_naming_the_field(state: str) -> None:
    violations = validate_result({**START, "state": state})
    assert fields(violations) == ["state"]


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("state", ["complete", "failed", "blocked"])
def test_each_end_state_passes_with_the_fields_of_a_done_result(state: str) -> None:
    result = {**START, "state": state, **EVERY_RESULT_DONE}
    assert validate_result(result) == []


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("state", ["complete", "failed", "blocked"])
@pytest.mark.parametrize("field", ["tickets_read", "discoveries"])
def test_an_ended_result_without_a_done_field_fails_naming_it(
    state: str, field: str
) -> None:
    result = {**START, "state": state, **EVERY_RESULT_DONE}
    del result[field]
    assert fields(validate_result(result)) == [field]


@pytest.mark.xfail(strict=True)
def test_discoveries_take_a_ticket_or_text() -> None:
    result = {
        **START,
        "state": "complete",
        "tickets_read": ["pandoscope/pandoscope#120", "pandoscope/skills#319"],
        "discoveries": ["pandoscope/skills#330", "The driver writes no link."],
    }
    assert validate_result(result) == []


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize(
    ("field", "items"),
    [
        ("tickets_read", ["#120"]),
        ("discoveries", [""]),
    ],
)
def test_a_done_field_item_out_of_form_fails_naming_it(
    field: str, items: list[str]
) -> None:
    result = {**START, "state": "complete", **EVERY_RESULT_DONE, field: items}
    assert fields(validate_result(result)) == [f"{field}/0"]


@pytest.mark.xfail(strict=True)
def test_a_checkout_without_its_commit_fails_naming_it() -> None:
    start = {**START, "checkouts": [{"repository": "pandoscope/waybill"}]}
    assert fields(validate_result(start)) == ["checkouts/0/commit"]


@pytest.mark.xfail(strict=True)
def test_a_complete_reviewer_result_without_findings_fails() -> None:
    result = reviewer_result()
    del result["findings"]
    assert fields(validate_result(result)) == ["findings"]


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("field", ["pr", "head", "pass", "model_tier"])
def test_a_complete_reviewer_result_without_a_review_field_fails(field: str) -> None:
    result = reviewer_result()
    del result[field]
    assert fields(validate_result(result)) == [field]


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("state", ["incomplete", "failed", "blocked"])
def test_a_reviewer_result_not_complete_needs_no_findings(state: str) -> None:
    result = {**START, "role": "reviewer", "state": state}
    if state != "incomplete":
        result.update(EVERY_RESULT_DONE)
    assert validate_result(result) == []


@pytest.mark.parametrize("driver_result", DRIVER_RESULTS)
def test_the_driver_results_pass_the_drivers_schema(
    driver_result: dict[str, Any],
) -> None:
    # The examples of the next test are what the driver accepts today.
    jsonschema.Draft202012Validator(DRIVER_SCHEMA).validate(driver_result)


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("driver_result", DRIVER_RESULTS)
def test_a_driver_result_passes_with_the_fields_of_every_result(
    driver_result: dict[str, Any],
) -> None:
    result = {
        **{key: value for key, value in START.items() if key != "order_id"},
        **driver_result,
        "role": "reviewer",
        "state": "complete",
        **EVERY_RESULT_DONE,
    }
    assert validate_result(result) == []


@pytest.mark.xfail(strict=True)
def test_a_finding_has_the_fields_the_drivers_schema_gives_it() -> None:
    schema = json.loads(SCHEMA_PATH.read_text())
    driver = DRIVER_SCHEMA["properties"]
    assert schema["$defs"]["finding"] == driver["findings"]["items"]
    for field in ("pr", "head", "pass", "model_tier"):
        assert schema["$defs"][field] == driver[field], field


@pytest.mark.xfail(strict=True)
def test_a_finding_without_a_driver_field_fails_naming_it() -> None:
    finding = {key: value for key, value in FINDING.items() if key != "rule"}
    result = reviewer_result(findings=[finding])
    assert fields(validate_result(result)) == ["findings/0/rule"]


@pytest.mark.xfail(strict=True)
def test_a_fix_result_with_both_dispositions_passes() -> None:
    result = fix_result(
        [
            {"finding": 0, "disposition": "addressed", "commit": "f262a81"},
            {"finding": 1, "disposition": "declined", "reason": "out of the ticket"},
        ]
    )
    assert validate_result(result) == []


@pytest.mark.xfail(strict=True)
def test_an_addressed_disposition_without_a_commit_fails() -> None:
    result = fix_result([{"finding": 0, "disposition": "addressed"}])
    assert fields(validate_result(result)) == ["dispositions/0/commit"]


@pytest.mark.xfail(strict=True)
def test_a_declined_disposition_without_a_reason_fails() -> None:
    result = fix_result([{"finding": 0, "disposition": "declined"}])
    assert fields(validate_result(result)) == ["dispositions/0/reason"]


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize(
    "entry",
    [
        {"finding": 0, "disposition": "ignored", "reason": "x"},
        {"finding": 0, "disposition": "declined", "reason": ""},
        {"finding": 0, "disposition": "addressed", "commit": "HEAD"},
    ],
)
def test_a_disposition_out_of_form_fails(entry: dict[str, Any]) -> None:
    assert validate_result(fix_result([entry])) != []


@pytest.mark.xfail(strict=True)
def test_a_complete_fix_result_without_dispositions_fails() -> None:
    result = fix_result([])
    del result["dispositions"]
    assert fields(validate_result(result)) == ["dispositions"]


@pytest.mark.xfail(strict=True)
def test_a_complete_build_result_needs_no_dispositions() -> None:
    result = {**START, "pass": "build", "state": "complete", **EVERY_RESULT_DONE}
    assert validate_result(result) == []


@pytest.mark.xfail(strict=True)
def test_a_top_level_field_the_schema_does_not_name_passes() -> None:
    assert validate_result({**START, "suggested_fix": {"any": "shape"}}) == []
    assert validate_result(reviewer_result(next_order="review_prose_opus")) == []


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("data", [[], "result", None, 3])
def test_a_result_that_is_no_object_fails(data: Any) -> None:
    assert validate_result(data) == ["result: the result is not a JSON object"]


@pytest.mark.xfail(strict=True)
def test_every_failure_is_named() -> None:
    start = {key: value for key, value in START.items() if key != "session_id"}
    start["state"] = "done"
    assert sorted(fields(validate_result(start))) == ["session_id", "state"]


ROOT = Path(__file__).parents[3]


@pytest.mark.xfail(strict=True)
def test_the_readme_names_the_schema_and_the_command() -> None:
    readme = (ROOT / "README.md").read_text()
    line = next(
        line for line in readme.splitlines() if "`pandoscope result check" in line
    )
    assert "(docs/orders.md#pandoscope-result-check-file)" in line
    assert "`src/pandoscope/reinset/schemas/result.json`" in readme


@pytest.mark.xfail(strict=True)
def test_the_orders_page_names_every_field_of_the_schema() -> None:
    page = (ROOT / "docs" / "orders.md").read_text()
    schema = json.loads(SCHEMA_PATH.read_text())
    named = set(schema["properties"])
    for definition in ("checkout", "disposition"):
        named |= set(schema["$defs"][definition]["properties"])
    for field in sorted(named):
        assert f"`{field}`" in page, field
