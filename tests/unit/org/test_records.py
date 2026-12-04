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


def test_a_dry_run_s_drift_is_a_pending_change_for_the_owner() -> None:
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
    assert records[1].who == "owner"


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


def test_a_change_waits_on_the_owner_and_only_what_the_tool_did_is_the_tool_s() -> None:
    """A CHANGE needs the owner's approval: who is owner (#86 review, 6)."""
    assert Record("o/lean", "CHANGE").who == "owner"
    assert Record("o/lean", "DONE").who == "tool"


def sides(records: list[Record]) -> list[tuple[str, str | None, str | None]]:
    return [(record.text, record.desired, record.observed) for record in records]


def test_a_pending_creation_and_stamp_name_both_sides() -> None:
    reports = [
        StepReport(
            "exists",
            "would create",
            ["not visible to principal: absent, or private and unreadable"],
        ),
        StepReport("first commit", "would stamp", [f"at v5.1.0, commit {'ab' * 20}"]),
    ]

    records = from_steps("o/lean", reports, planned=True)

    assert [(r.desired, r.observed) for r in records] == [
        ("present", "not visible to principal"),
        (f"main from the template at v5.1.0, commit {'ab' * 20}", "no main"),
    ]


@pytest.mark.parametrize(
    ("line", "desired", "observed"),
    [
        (
            "credentials: DRIFT   lean var X: repo has 'a', config wants 'b'",
            "b",
            "a",
        ),
        (
            "settings: DRIFT   lean has_wiki: true, declared false (would fix)",
            "false",
            "true",
        ),
        (
            "collaborators: DRIFT   lean bob: write, declared triage (would fix)",
            "triage",
            "write",
        ),
        (
            "credentials: DRIFT   lean secret T: missing (would fix)",
            "present",
            "absent",
        ),
        (
            "rulesets: DRIFT   lean ruleset 'x': differs from the canonical body"
            " (would fix)",
            "the canonical body",
            "another body",
        ),
        ("OK o/lean is private", "private", "private"),
        ("MISSING o/lean is public: the entry says private", "private", "public"),
        ("OK o/lean's default branch is main", "main", "main"),
        ("MISSING o/lean's default branch is dev: it should be main", "main", "dev"),
        ("OK o/lean has ruleset protect-main", "present", "present"),
        (
            "MISSING o/lean has ruleset protect-main: it is not there",
            "present",
            "absent",
        ),
        ("OK helper-bot has write on o/lean", "write", "write"),
        ("MISSING helper-bot has read on o/lean: it needs write", "write", "read"),
        ("needs /m/.secrets/T: missing", "present", "missing"),
    ],
)
def test_a_line_names_both_sides_where_its_words_hold_them(
    line: str, desired: str, observed: str
) -> None:
    reports = [StepReport("check", "MISSING", ["first", line])]

    records = from_steps("o/lean", reports, planned=True)

    assert (records[-1].desired, records[-1].observed) == (desired, observed)


@pytest.mark.parametrize(
    "line",
    [
        "rulesets: DRIFT   lean ruleset 'x': outside the ruleset's scope 'only:meta'"
        " (would fix)",
        "credentials: DRIFT   lean var X: outside the credential's scope 'only:meta'"
        " (would fix)",
        "credentials: DRIFT   lean var X: repo-level copy shadows the org value"
        " (would fix)",
    ],
)
def test_a_planned_line_that_deletes_is_a_delete_for_the_owner(line: str) -> None:
    """Every deletion stands apart from the other changes (second-round ruling 11)."""
    reports = [StepReport("reconcile", "DRIFT", [line])]

    records = from_steps("o/lean", reports, planned=True)

    assert [record.state for record in records] == ["CHANGE", "DELETE"]
    assert records[1].who == "owner"
    assert exit_code(VERIFIED, records[1:]) == 1


def test_a_step_names_what_it_checked_or_found_not_its_state_twice() -> None:
    """Section 5 of the #86 review: 'check: OK', 'exists: exists', 'FAILED'."""
    reports = [
        StepReport("exists", "exists"),
        StepReport("exists", "created"),
        StepReport("first commit", "present"),
        StepReport("first commit", "FAILED", ["command failed (exit 1)", "hooks"]),
        StepReport("reconcile", "converged"),
        StepReport("check", "OK", ["OK o/lean is private", "OK x has write on o/lean"]),
        StepReport(
            "check", "MISSING", ["OK o/lean is private", "MISSING o/lean has x: y"]
        ),
    ]

    records = from_steps("o/lean", reports, planned=False)

    texts = [r.text for r in records if r.text.split()[0] not in ("OK", "MISSING")]
    assert texts == [
        "present on the forge",
        "created on the forge",
        "main has commits; not stamped again",
        "failed: command failed (exit 1)",
        "command failed (exit 1)",
        "hooks",
        "every reconciler ran and found nothing to change",
        "all 2 points hold",
        "1 of 2 points missing",
    ]
    for record in records:
        assert record.text != record.state


def test_a_converged_reconcile_counts_what_it_changed() -> None:
    """Finding 4 of the trial of #86: 'found nothing to change' above FIXED lines."""
    fixed = [
        "settings: FIXED   lean has_wiki: true, declared false",
        "settings: FIXED   lean allow_squash_merge: true, declared false",
        "credentials: FIXED   lean variable LABELS_SYNC_ENABLED set",
        "settings: NOTE    lean has_discussions: not exposed on the current plan",
    ]
    reports = [
        StepReport("reconcile", "converged", fixed),
        StepReport("reconcile", "converged", [fixed[0]]),
        StepReport("reconcile", "converged", [fixed[3]]),
    ]

    records = from_steps("o/lean", reports, planned=False)

    reconcilers = ("settings", "credentials")
    steps = [r.text for r in records if r.text.split(":")[0] not in reconcilers]
    assert steps == [
        "changed 2 settings and 1 credential",
        "changed 1 setting",
        "every reconciler ran and found nothing to change",
    ]


def test_a_reconcile_difference_is_one_line_and_the_step_counts() -> None:
    """Finding 6 of the trial of #86: 'DRIFT (settings: DRIFT ...)', then the line."""
    line = "settings: DRIFT   lean has_wiki: true, declared false"
    reports = [
        StepReport("reconcile", "DRIFT", [line]),
        StepReport(
            "reconcile",
            "MANUAL",
            [line, "credentials: MANUAL  app x: install it on lean"],
        ),
        StepReport("reconcile", "unread", ["credentials: UNREAD orgs/o/x (why)"]),
    ]

    records = from_steps("o/lean", reports, planned=False)

    assert [r.text for r in records if line in r.text] == [line, line]
    steps = [r.text for r in records if ": " not in r.text]
    assert steps == [
        "1 setting to change",
        "1 setting to change; 1 credential for a person to do",
        "1 credential not read",
    ]
