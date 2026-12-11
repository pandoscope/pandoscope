"""The org commands' output, as the trials of #96 found it (#137)."""

from __future__ import annotations

import pytest

from pandoscope.org.records import from_steps
from pandoscope.org.reposync import StepReport


def test_a_check_counts_its_notes_among_its_points() -> None:
    """Finding 4 of #137: 'all 2 points hold' for a check of three points."""
    lines = [
        "OK o/lean is private",
        "NOTE o/lean: the forge's plan holds no rulesets on a private repo",
        "OK x has write on o/lean",
    ]
    reports = [
        StepReport("check", "OK", lines),
        StepReport("check", "OK", [lines[0], lines[2]]),
        StepReport("check", "MISSING", [*lines, "MISSING o/lean has ruleset y"]),
    ]

    records = from_steps("o/lean", reports, planned=False)

    steps = [r.text for r in records if r.text.split()[0] not in ("OK", "NOTE")]
    assert steps == [
        "2 of 3 points hold; 1 is a NOTE",
        "all 2 points hold",
        "1 of 4 points missing",
        "MISSING o/lean has ruleset y",
    ]


@pytest.mark.xfail(strict=True, reason="red: #137 finding 3")
def test_the_plan_of_a_repository_not_created_yet_says_up_to_what_it_sets() -> None:
    """Finding 3 of #137: "would set 7 settings" where the result changed 4."""
    lines = [
        "the repo does not exist yet",
        "will set setting has_wiki = false (pandoscope's settings)",
        "will set setting has_issues = true (pandoscope's settings)",
        "will set variable LABELS_SYNC_ENABLED = true (org.yml org_settings)",
    ]
    reports = [
        StepReport("reconcile", "would reconcile", lines),
        StepReport("reconcile", "would reconcile", lines[:2]),
    ]

    records = from_steps("o/lean", reports, planned=True)

    steps = [r.text for r in records if not r.text.startswith(("the ", "will "))]
    assert steps == [
        "would set up to 2 settings and 1 variable",
        "would set up to 1 setting",
    ]
