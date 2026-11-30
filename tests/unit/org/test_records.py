"""The report records of status and apply, and their exit codes (#77)."""

from __future__ import annotations

import json

import pytest

from pandoscope.org.records import (
    AS_OF_SNAPSHOT,
    UNKNOWN,
    VERIFIED,
    Record,
    exit_code,
    from_steps,
    render_json,
    render_text,
)
from pandoscope.org.reposync import StepReport


def test_verified_and_equal_exits_0_with_notes() -> None:
    records = [Record("o/lean", "OK"), Record("o/lean", "NOTE", "no rulesets")]
    assert exit_code(VERIFIED, records) == 0


@pytest.mark.parametrize(
    "state", ["CHANGE", "DRIFT", "MISSING", "MANUAL", "FAILED", "SKIPPED", "APPROVAL"]
)
def test_a_difference_or_a_step_for_someone_exits_1(state: str) -> None:
    assert exit_code(VERIFIED, [Record("o/lean", state)]) == 1
    assert exit_code(UNKNOWN, [Record("o/lean", state)]) == 1


@pytest.mark.parametrize("grade", [AS_OF_SNAPSHOT, UNKNOWN])
def test_equal_but_not_verified_exits_3(grade: str) -> None:
    assert exit_code(grade, [Record("o/lean", "OK")]) == 3


def test_a_dry_run_s_drift_is_a_pending_change_for_the_tool() -> None:
    reports = [
        StepReport("exists", "exists"),
        StepReport("reconcile", "DRIFT", ["rulesets: DRIFT   lean  protect-main"]),
    ]

    records = from_steps("o/lean", reports, planned=True)

    states = [(record.what, record.state) for record in records]
    assert states == [
        ("o/lean exists", "OK"),
        ("o/lean reconcile", "CHANGE"),
        ("o/lean reconcile", "CHANGE"),
    ]
    assert records[1].who == "tool"


def test_drift_after_a_run_that_was_not_dry_is_the_owner_s() -> None:
    reports = [StepReport("reconcile", "DRIFT", ["rulesets: DRIFT   lean  x"])]
    records = from_steps("o/lean", reports, planned=False)
    assert [record.state for record in records] == ["DRIFT", "DRIFT"]
    assert records[0].who == "owner"


def test_each_line_s_leading_word_is_its_state() -> None:
    reports = [
        StepReport(
            "check",
            "MISSING",
            [
                "OK o/lean is private",
                "MISSING helper-bot has read on o/lean: it needs write",
                "NOTE o/lean: the plan holds no rulesets",
            ],
        ),
        StepReport("reconcile", "converged", ["credentials: FIXED var X"]),
        StepReport(
            "reconcile",
            "would reconcile",
            ["the repo does not exist yet", "needs /m/.secrets/T: missing"],
        ),
        StepReport("exists", "created"),
        StepReport("reconcile", "incomplete", ["credentials: skipped"]),
    ]

    records = from_steps("o/lean", reports, planned=False)

    assert [record.state for record in records] == [
        "MISSING",
        "OK",
        "MISSING",
        "NOTE",
        "OK",
        "DONE",
        "CHANGE",
        "INFO",
        "MISSING",
        "DONE",
        "SKIPPED",
        "SKIPPED",
    ]


def test_a_record_renders_as_one_line_and_as_one_json_object() -> None:
    record = Record(
        "o/lean variables LABELS",
        "DRIFT",
        "live has false",
        desired="true",
        observed="false",
    )

    assert render_text(record) == "DRIFT    o/lean variables LABELS: live has false"
    assert render_text(Record("o/lean", "INFO", "member of o")) == "o/lean: member of o"
    assert json.loads(render_json(record)) == {
        "what": "o/lean variables LABELS",
        "state": "DRIFT",
        "text": "live has false",
        "desired": "true",
        "observed": "false",
        "grade": "verified",
        "who": "owner",
    }
    assert "\n" not in render_json(record)
