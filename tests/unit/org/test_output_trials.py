"""The org commands' output, as the trials of #96 found it (#137)."""

from __future__ import annotations

import pytest

from pandoscope.org.records import from_steps
from pandoscope.org.reposync import StepReport


@pytest.mark.xfail(strict=True, reason="red: #137 finding 4")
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
