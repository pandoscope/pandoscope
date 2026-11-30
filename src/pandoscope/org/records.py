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

import json
from dataclasses import asdict, dataclass

from pandoscope.org.reposync import StepReport

# The grades: of a whole report, and of what one record observed.
VERIFIED = "verified"
AS_OF_SNAPSHOT = "as of the snapshot"
UNKNOWN = "unknown"
# The states that exit 1: a difference, or someone has to act.
ACT = ("CHANGE", "DRIFT", "MISSING", "MANUAL", "FAILED", "SKIPPED", "APPROVAL")
# The states that do not: equal, done by this run, a limit nobody can change, a fact.
QUIET = ("OK", "DONE", "NOTE", "INFO")
# A step's state word, as the per-repo steps report it, and its record state.
STEP_STATES = {
    "exists": "OK",
    "present": "OK",
    "not stamped": "OK",
    "converged": "OK",
    "OK": "OK",
    "created": "DONE",
    "stamped": "DONE",
    "would create": "CHANGE",
    "would stamp": "CHANGE",
    "would reconcile": "CHANGE",
    "DRIFT": "DRIFT",
    "MISSING": "MISSING",
    "MANUAL": "MANUAL",
    "FAILED": "FAILED",
    "incomplete": "SKIPPED",
    "skipped": "SKIPPED",
}
# A line's leading word, as the check and meta's reconcilers write it.
LINE_STATES = {
    "OK": "OK",
    "MISSING": "MISSING",
    "MANUAL": "MANUAL",
    "NOTE": "NOTE",
    "DRIFT": "DRIFT",
    "FIXED": "DONE",
    "skipped": "SKIPPED",
    "skipped:": "SKIPPED",
}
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

    One record per step, then one per line of it;
    a step's only line is also in the step's text, and a record of its own
    only when it has a state.
    ``planned`` marks a dry run: a reconciler's DRIFT is then a pending CHANGE.
    A line's leading OK, MISSING, MANUAL, NOTE, DRIFT or FIXED is its state;
    ``needs <file>: missing`` is MISSING; any other line is INFO.
    """
    records: list[Record] = []
    for report in reports:
        what = f"{full} {report.step}"
        state = _planned(STEP_STATES[report.state], planned=planned)
        single = report.lines[0] if len(report.lines) == 1 else None
        text = f"{report.state} ({single})" if single else report.state
        records.append(Record(what, state, text, observed=report.state, grade=grade))
        for line in report.lines:
            line_state = _line_state(line, planned=planned)
            if single and line_state == "INFO":
                continue
            records.append(Record(what, line_state, line, grade=grade))
    return records


def exit_code(grade: str, records: list[Record]) -> int:
    """
    Return the exit code of a report of ``grade`` with ``records``.

    1 when any record's state is in ``ACT``; else 0 when ``grade`` is verified;
    else 3.
    """
    if any(record.state in ACT for record in records):
        return 1
    return 0 if grade == VERIFIED else 3


def render_text(record: Record) -> str:
    """Return ``record`` as one line: an INFO record without its state."""
    words = f"{record.what}: {record.text}" if record.text else record.what
    if record.state == "INFO":
        return words
    return f"{record.state:<8} {words}"


def render_json(record: Record) -> str:
    """Return ``record`` as one JSON object on one line, with ``who``."""
    return json.dumps({**asdict(record), "who": record.who}, sort_keys=False)


def _planned(state: str, *, planned: bool) -> str:
    """A dry run's DRIFT is what the run would change: a CHANGE for the tool."""
    return "CHANGE" if planned and state == "DRIFT" else state


def _line_state(line: str, *, planned: bool) -> str:
    """
    Return the state of one line of a step.

    A reconciler's line is ``<reconciler>: <its line>``;
    the state is the leading word of its line.
    """
    words = line.split()
    if line.startswith("needs ") and line.endswith(": missing"):
        return "MISSING"
    for word in words[:2]:
        if word in LINE_STATES:
            return _planned(LINE_STATES[word], planned=planned)
    return "INFO"
