"""
A write the run granted, where the check that follows reads the access from before it.

Finding 1 of #137: the reconcile grants the org's agent write, and the check
reads the agent's permission right after; the forge may still name the old
one there, and show write a moment later. The check then says the grant,
not a missing write. Whether the grant took is the read-back's to say
(``readback``): it reconciles again once the check has run.
"""

from __future__ import annotations

import re

from pandoscope.org.reposync import StepReport

# The collaborators reconciler's grant (``synccollab._agent``), as the
# reconcile step names it, and the check's missing write (``checks._agent_line``).
GRANT = re.compile(
    r"^collaborators: FIXED\s+(?P<repo>\S+) (?P<agent>\S+):"
    r" \S+, declared write \(the org's agent\)$"
)
NEEDS = re.compile(
    r"^MISSING (?P<agent>\S+) has (?P<held>\S+) on (?P<full>\S+): it needs write$"
)
GRANTED = "FIXED {agent} has {held} on {full}: write granted in this run"


def granted_in_run(owner: str, steps: list[StepReport]) -> list[StepReport]:
    """
    Return ``steps``; a check's missing write that this run's reconcile granted says so.

    ``steps`` are one repository of ``owner``'s, in order. In a MISSING check,
    the line is FIXED instead of MISSING, and the check's state follows its lines:
    MISSING when any line is, else MANUAL when any line is, else OK.
    """
    granted = {
        (f"{owner}/{found['repo']}", found["agent"])
        for step in steps
        if step.step == "reconcile"
        for found in map(GRANT.match, step.lines)
        if found
    }
    if not granted:
        return steps
    return [
        _check(step, granted)
        if (step.step, step.state) == ("check", "MISSING")
        else step
        for step in steps
    ]


def _check(step: StepReport, granted: set[tuple[str, str]]) -> StepReport:
    """Return the check ``step`` with each write in ``granted`` said as granted."""
    lines = []
    for line in step.lines:
        found = NEEDS.match(line)
        if found and (found["full"], found["agent"]) in granted:
            line = GRANTED.format(**found.groupdict())
        lines.append(line)
    for state in ("MISSING", "MANUAL"):
        if any(line.startswith(state) for line in lines):
            return StepReport("check", state, lines)
    return StepReport("check", "OK", lines)
