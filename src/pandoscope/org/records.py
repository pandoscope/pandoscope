"""
The report of ``status`` and ``apply``: one record per line, and the exit code (#77).

A record says what it is about, its state, what config desires,
what was observed, the grade of what was observed, and who can act.
``--json`` prints each record as one JSON object per line;
the text form prints each as one line.

Exit codes (second-round ruling 2 of #75):
0 verified equal; 1 different, or someone has to act;
2 refused input; 3 not verified.
"""

from __future__ import annotations

from dataclasses import dataclass

from pandoscope.org.reposync import StepReport

# The grades: of a whole report, and of what one record observed.
VERIFIED = "verified"
AS_OF_SNAPSHOT = "as of the snapshot"
UNKNOWN = "unknown"
# The states that exit 1: a difference, or someone has to act.
ACT = ("CHANGE", "DRIFT", "MISSING", "MANUAL", "FAILED", "SKIPPED", "APPROVAL")
# The states that do not: equal, done by this run, a limit nobody can change, a fact.
QUIET = ("OK", "DONE", "NOTE", "INFO")
WHO = {
    "CHANGE": "tool",
    "DONE": "tool",
    "DRIFT": "owner",
    "MISSING": "owner",
    "MANUAL": "owner",
    "FAILED": "owner",
    "SKIPPED": "owner",
    "APPROVAL": "owner",
    "OK": "nobody",
    "NOTE": "nobody",
    "INFO": "nobody",
}


@dataclass(frozen=True)
class Record:
    """
    One line of a report.

    ``what`` names the object; ``state`` is one of ``ACT`` or ``QUIET``;
    ``text`` is the line's words; ``desired`` and ``observed`` the two sides
    where they are known; ``grade`` how ``observed`` is known
    (``verified``: from live in this run; ``as of the snapshot``; ``unknown``).
    """

    what: str
    state: str
    text: str = ""
    desired: str | None = None
    observed: str | None = None
    grade: str = VERIFIED

    @property
    def who(self) -> str:
        """Return who can act on the record: ``tool``, ``owner`` or ``nobody``."""
        return WHO[self.state]


def from_steps(
    full: str, reports: list[StepReport], *, planned: bool, grade: str = VERIFIED
) -> list[Record]:
    """
    Return the records of what the per-repo steps of ``full`` reported.

    One record per step, then one per line of it.
    ``planned`` marks a dry run: a reconciler's DRIFT is then a pending CHANGE.
    A line's leading OK, MISSING, MANUAL, NOTE, DRIFT or FIXED is its state;
    ``needs <file>: missing`` is MISSING; any other line is INFO.
    """
    raise NotImplementedError


def exit_code(grade: str, records: list[Record]) -> int:
    """
    Return the exit code of a report of ``grade`` with ``records``.

    1 when any record's state is in ``ACT``; else 0 when ``grade`` is verified;
    else 3.
    """
    raise NotImplementedError


def render_text(record: Record) -> str:
    """Return ``record`` as one line: an INFO record without its state."""
    raise NotImplementedError


def render_json(record: Record) -> str:
    """Return ``record`` as one JSON object on one line, with ``who``."""
    raise NotImplementedError
