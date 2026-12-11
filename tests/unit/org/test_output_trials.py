"""The org commands' output, as the trials of #96 found it (#137)."""

from __future__ import annotations

import argparse
import sys

import pytest

from pandoscope import cli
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


class Piped:
    """A stream into ``said``: buffered as a pipe buffers stdout, or not at all."""

    def __init__(self, said: list[str], *, buffered: bool) -> None:
        self.said, self.buffered, self.held = said, buffered, ""

    def write(self, text: str) -> int:
        self.held += text
        if not self.buffered:
            self.flush()
        return len(text)

    def flush(self) -> None:
        if self.held:
            self.said.append(self.held)
        self.held = ""


@pytest.mark.xfail(strict=True, reason="red: #137 finding 6")
def test_an_error_follows_what_stdout_said_before_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Finding 6 of #137: with stdout piped, "error:" stood before "acting as"."""
    said: list[str] = []
    monkeypatch.setattr(sys, "stdout", Piped(said, buffered=True))
    monkeypatch.setattr(sys, "stderr", Piped(said, buffered=False))

    def fails(_: argparse.Namespace) -> int:
        print("acting as principal (gh)")
        msg = "gh api orgs/o: HTTP 502"
        raise RuntimeError(msg)

    monkeypatch.setattr(cli, "run_verb", fails)

    code = cli.main(["status", "org", "--meta", "meta"])

    assert code == 3
    assert "".join(said) == "acting as principal (gh)\nerror: gh api orgs/o: HTTP 502\n"
