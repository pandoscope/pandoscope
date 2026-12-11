"""
The read-back of a repository's reconcile, as ``apply org`` runs it (ruling 5 of #96).

A reconciler says FIXED once the forge accepted a write; the forge may keep the
old state all the same (finding 2 of the trial of #86). So after a repository's
writes the reconcilers run again, dry: a fix whose subject the dry run would
still fix did not take, and is DRIFT, never DONE (finding 1 of the sonnet
review of #130). This covers every per-repository write of a reconciler:
settings, variables, secrets, rulesets, collaborators and app coverage.
"""

from __future__ import annotations

import re

from pandoscope.org.checks import plan_settings
from pandoscope.org.forge import Run
from pandoscope.org.member import Member
from pandoscope.org.ownreconcile import reconcile_step
from pandoscope.org.reconcilers import Reconcilers
from pandoscope.org.records import Record

# A reconcile line as a step names it: "<reconciler>: <STATE>  <subject>: <detail>".
# Every reconciler words a fix and its dry run's "(would fix)" with one subject.
LINE = re.compile(
    r"^(?P<sync>\S+): (?P<state>FIXED|DRIFT)\s+(?P<subject>[^:]+): (?P<detail>.*)$"
)
WOULD_FIX = " (would fix)"


def read_back(
    member: Member, reconcilers: Reconcilers, records: list[Record], *, run: Run
) -> list[Record]:
    """
    Return ``records`` of ``member``'s writes, as the forge holds them now.

    Reconciles ``member`` again, dry, when a record is a reconciler's fix;
    ``not_taken`` grades each fix against it.
    Raises what the dry reconcile raises.
    """
    if not any(_fix(record) for record in records):
        return records
    again = reconcile_step(
        member.org,
        reconcilers.conf,
        reconcilers.reconcile,
        dry_run=True,
        limited=lambda entry: plan_settings(member.org, entry, run),
    )(member.repo)
    return not_taken(records, again.lines)


def not_taken(records: list[Record], again: list[str]) -> list[Record]:
    """
    Return ``records``; a DONE fix that a dry reconcile would still make is DRIFT.

    ``again`` are the dry reconcile's lines; a fix and the dry run's line
    match by reconciler and subject.
    """
    left = set()
    for line in again:
        found = LINE.match(line)
        if found and found["state"] == "DRIFT" and line.endswith(WOULD_FIX):
            left.add((found["sync"], found["subject"]))
    out = []
    for record in records:
        found = _fix(record)
        if found is None or (found["sync"], found["subject"]) not in left:
            out.append(record)
            continue
        text = f"{record.text}; a reconcile after the run would fix it again: not taken"
        out.append(Record(record.what, "DRIFT", text, record.desired, record.observed))
    return out


def _fix(record: Record) -> re.Match[str] | None:
    """Return the parts of ``record``'s fix line, when it is a DONE fix."""
    if record.state != "DONE":
        return None
    found = LINE.match(record.text)
    if found is None or found["state"] != "FIXED":
        return None
    return found
