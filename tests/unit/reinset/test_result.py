from __future__ import annotations

import copy
import json
import re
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


def test_the_start_file_of_the_driver_passes() -> None:
    assert validate_result(START) == []


@pytest.mark.parametrize(
    "link", [f"https://claude.ai/code/{SESSION_ID}", "https://example.com/x"]
)
def test_a_result_that_holds_the_sessions_link_fails_naming_it(link: str) -> None:
    # The principal's ruling of 2026-12-08: the result holds no link to the
    # session, because the link repeats `session_id`.
    start = {**START, "session_url": link}
    assert fields(validate_result(start)) == ["session_url"]


@pytest.mark.parametrize(
    "field", ["order_id", "role", "session_id", "checkouts", "state"]
)
def test_a_start_file_without_a_start_field_fails_naming_it(field: str) -> None:
    start = {key: value for key, value in START.items() if key != field}
    violations = validate_result(start)
    assert fields(violations) == [field]
    assert f"'{field}' is a required property" in violations[0]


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


@pytest.mark.parametrize("state", ["done", "", "Complete"])
def test_a_state_outside_the_four_fails_naming_the_field(state: str) -> None:
    violations = validate_result({**START, "state": state})
    assert fields(violations) == ["state"]


# A failed result names why it failed (pandoscope#168).
FAILED = {"error": "the branch claude/pando168-implement-1 is not on origin"}


@pytest.mark.parametrize("state", ["complete", "failed", "blocked"])
def test_each_end_state_passes_with_the_fields_of_a_done_result(state: str) -> None:
    result = {**START, "state": state, **EVERY_RESULT_DONE}
    if state == "failed":
        result.update(FAILED)
    assert validate_result(result) == []


@pytest.mark.parametrize("state", ["complete", "blocked"])
@pytest.mark.parametrize("field", ["tickets_read", "discoveries"])
def test_an_ended_result_without_a_done_field_fails_naming_it(
    state: str, field: str
) -> None:
    result = {**START, "state": state, **EVERY_RESULT_DONE}
    del result[field]
    assert fields(validate_result(result)) == [field]


@pytest.mark.xfail(strict=True)
def test_a_failed_result_without_its_error_fails_naming_it() -> None:
    result = {**START, "state": "failed", **EVERY_RESULT_DONE}
    assert fields(validate_result(result)) == ["error"]


@pytest.mark.xfail(strict=True)
def test_a_failed_result_with_an_empty_error_fails_naming_it() -> None:
    result = {**START, "state": "failed", "error": ""}
    assert fields(validate_result(result)) == ["error"]


@pytest.mark.xfail(strict=True)
def test_a_failed_result_needs_no_done_field() -> None:
    # The driver that writes a failed end does not invent the tickets
    # a worker read: a failed result names its error instead (pandoscope#168).
    result = {**START, "state": "failed", **FAILED}
    assert validate_result(result) == []


BUILD_END = {
    "pass": "build",
    "model_tier": "opus",
    "branch": "claude/pando120-implement-2",
    "head": "3d7e1273e65b4270f058efb4f7e9f1502827f2e8",
    "pr": "pandoscope/pandoscope#121",
}


def test_a_complete_build_result_names_its_branch_head_and_pull_request() -> None:
    result = {**START, "state": "complete", **EVERY_RESULT_DONE, **BUILD_END}
    assert validate_result(result) == []


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("branch", ["", 3])
def test_a_branch_out_of_form_fails_naming_it(branch: Any) -> None:
    result = {**START, "state": "complete", **EVERY_RESULT_DONE, **BUILD_END}
    result["branch"] = branch
    assert fields(validate_result(result)) == ["branch"]


ENTRY = {"file": "review-x.yml", "finding": "0", "status": "fixed x/y@abc1234"}


def test_a_fix_result_names_each_entry_with_its_status() -> None:
    result = fix_result([])
    result["entries"] = [ENTRY]
    assert validate_result(result) == []


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("field", ["file", "finding", "status"])
def test_an_entry_without_a_field_fails_naming_it(field: str) -> None:
    result = fix_result([])
    result["entries"] = [{k: v for k, v in ENTRY.items() if k != field}]
    assert fields(validate_result(result)) == [f"entries/0/{field}"]


def test_discoveries_take_a_ticket_or_text() -> None:
    result = {
        **START,
        "state": "complete",
        "tickets_read": ["pandoscope/pandoscope#120", "pandoscope/skills#319"],
        "discoveries": ["pandoscope/skills#330", "The driver writes no link."],
    }
    assert validate_result(result) == []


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


def test_a_checkout_without_its_commit_fails_naming_it() -> None:
    start = {**START, "checkouts": [{"repository": "pandoscope/waybill"}]}
    assert fields(validate_result(start)) == ["checkouts/0/commit"]


def test_a_complete_reviewer_result_without_findings_fails() -> None:
    result = reviewer_result()
    del result["findings"]
    assert fields(validate_result(result)) == ["findings"]


@pytest.mark.parametrize("field", ["pr", "head", "pass", "model_tier"])
def test_a_complete_reviewer_result_without_a_review_field_fails(field: str) -> None:
    result = reviewer_result()
    del result[field]
    assert fields(validate_result(result)) == [field]


@pytest.mark.parametrize("state", ["incomplete", "failed", "blocked"])
def test_a_reviewer_result_not_complete_needs_no_findings(state: str) -> None:
    result = {**START, "role": "reviewer", "state": state}
    if state != "incomplete":
        result.update(EVERY_RESULT_DONE)
    if state == "failed":
        result.update(FAILED)
    assert validate_result(result) == []


@pytest.mark.parametrize("driver_result", DRIVER_RESULTS)
def test_the_driver_results_pass_the_drivers_schema(
    driver_result: dict[str, Any],
) -> None:
    # The examples of the next test are what the driver accepts today.
    jsonschema.Draft202012Validator(DRIVER_SCHEMA).validate(driver_result)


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


def test_a_finding_has_the_fields_the_drivers_schema_gives_it() -> None:
    schema = json.loads(SCHEMA_PATH.read_text())
    driver = DRIVER_SCHEMA["properties"]
    assert schema["$defs"]["finding"] == driver["findings"]["items"]
    for field in ("pr", "head", "pass", "model_tier"):
        assert schema["$defs"][field] == driver[field], field


def test_a_finding_without_a_driver_field_fails_naming_it() -> None:
    finding = {key: value for key, value in FINDING.items() if key != "rule"}
    result = reviewer_result(findings=[finding])
    assert fields(validate_result(result)) == ["findings/0/rule"]


def test_a_fix_result_with_both_dispositions_passes() -> None:
    result = fix_result(
        [
            {"finding": 0, "disposition": "addressed", "commit": "f262a81"},
            {"finding": 1, "disposition": "declined", "reason": "out of the ticket"},
        ]
    )
    assert validate_result(result) == []


def test_an_addressed_disposition_without_a_commit_fails() -> None:
    result = fix_result([{"finding": 0, "disposition": "addressed"}])
    assert fields(validate_result(result)) == ["dispositions/0/commit"]


def test_a_declined_disposition_without_a_reason_fails() -> None:
    result = fix_result([{"finding": 0, "disposition": "declined"}])
    assert fields(validate_result(result)) == ["dispositions/0/reason"]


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


def test_a_complete_fix_result_without_dispositions_fails() -> None:
    result = fix_result([])
    del result["dispositions"]
    assert fields(validate_result(result)) == ["dispositions"]


def test_a_complete_build_result_needs_no_dispositions() -> None:
    result = {**START, "pass": "build", "state": "complete", **EVERY_RESULT_DONE}
    assert validate_result(result) == []


def test_a_top_level_field_the_schema_does_not_name_passes() -> None:
    assert validate_result({**START, "suggested_fix": {"any": "shape"}}) == []
    assert validate_result(reviewer_result(next_order="review_prose_opus")) == []


@pytest.mark.parametrize("data", [[], "result", None, 3])
def test_a_result_that_is_no_object_fails(data: Any) -> None:
    assert validate_result(data) == ["result: the result is not a JSON object"]


def test_every_failure_is_named() -> None:
    start = {key: value for key, value in START.items() if key != "session_id"}
    start["state"] = "done"
    assert sorted(fields(validate_result(start))) == ["session_id", "state"]


ROOT = Path(__file__).parents[3]


def schema_fields() -> set[str]:
    """The fields the result schema names, at the top level and in its objects."""
    schema = json.loads(SCHEMA_PATH.read_text())
    named = set(schema["properties"])
    for definition in ("checkout", "disposition", "entry", "finding"):
        named |= set(schema["$defs"].get(definition, {}).get("properties", {}))
    return named


def readme_item(name: str) -> str:
    """The README's list item on a command, with its continuation lines."""
    lines = (ROOT / "README.md").read_text().splitlines()
    first = next(i for i, line in enumerate(lines) if f"`{name}" in line)
    item = [lines[first]]
    for line in lines[first + 1 :]:
        if not line.startswith("  "):
            break
        item.append(line)
    return "\n".join(item)


def test_the_readme_refers_to_the_schema_without_restating_its_fields() -> None:
    item = readme_item("pandoscope result check")
    assert "(docs/orders.md#pandoscope-result-check-file)" in item
    assert "`src/pandoscope/reinset/schemas/result.json`" in item
    prose = re.sub(r"`[^`]*`|\([^)]*\)", "", item)
    words = set(re.findall(r"[a-z_]+", prose.lower()))
    assert sorted(words & (schema_fields() - {"role"})) == []


def orders_page_section(title: str) -> str:
    """The section of the orders page under a level-two title, up to the next."""
    page = (ROOT / "docs" / "orders.md").read_text()
    return page.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]


def test_the_orders_page_refers_to_the_result_schema_without_restating_it() -> None:
    section = orders_page_section("The result file")
    assert "`src/pandoscope/reinset/schemas/result.json`" in section
    prose = re.sub(r"```.*?```", "", section, flags=re.DOTALL)
    assert [line for line in prose.splitlines() if line.startswith("|")] == []
    named = {field for field in schema_fields() if f"`{field}`" in prose}
    assert named == {"session_url"}


def test_the_orders_page_shows_the_start_file_of_the_driver() -> None:
    section = orders_page_section("The result file")
    examples = re.findall(r"```json\n(.*?)```", section, flags=re.DOTALL)
    assert len(examples) == 1
    example = json.loads(examples[0])
    assert example["state"] == "incomplete"
    assert set(example) == set(START)
    assert validate_result(example) == []


def described(schema: dict[str, Any], node: dict[str, Any]) -> bool:
    """Whether a field carries a description, or its local reference does."""
    if "description" in node:
        return True
    ref = node.get("$ref", "")
    if ref.startswith("#/$defs/"):
        return described(schema, schema["$defs"][ref.removeprefix("#/$defs/")])
    return False


@pytest.mark.xfail(strict=True)
def test_every_field_of_the_schema_says_what_it_holds() -> None:
    schema = json.loads(SCHEMA_PATH.read_text())
    objects = [schema] + [
        schema["$defs"][name]
        for name in ("checkout", "disposition", "entry", "finding")
    ]
    bare = [
        field
        for node in objects
        for field, rule in node["properties"].items()
        if not described(schema, rule)
    ]
    assert bare == []
