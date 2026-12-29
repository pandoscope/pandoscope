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
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass

from pandoscope.org.reposync import StepReport

# The grades: of a whole report, and of what one record observed.
VERIFIED = "verified"
# Live was read in this run, but not all of it (ruling 1 of #75, 2026-11-30).
NOT_VERIFIED = "not verified"
AS_OF_SNAPSHOT = "as of the snapshot"
UNKNOWN = "unknown"
# The states that exit 1: a difference, or someone has to act.
ACT = (
    "CHANGE",
    "DELETE",
    "DRIFT",
    "MISSING",
    "MANUAL",
    "FAILED",
    "SKIPPED",
    "APPROVAL",
)
# The states that do not: equal, done by this run, a limit nobody can change, a fact,
# and a read the caller may not do, which nobody has to act on but which
# leaves the report not verified (ruling 1 of #75, 2026-11-30).
QUIET = ("OK", "DONE", "NOTE", "INFO", "UNREAD")
# A step's state word, as the per-repo steps report it, and its record state.
STEP_STATES = {
    "exists": "OK",
    "present": "OK",
    "not stamped": "OK",
    "stamp missing": "MISSING",
    "wrong stamp": "MANUAL",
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
    "unread": "UNREAD",
}
# A line's leading word, as the check and the reconcilers write it.
LINE_STATES = {
    "OK": "OK",
    "MISSING": "MISSING",
    "MANUAL": "MANUAL",
    "NOTE": "NOTE",
    "DRIFT": "DRIFT",
    "FIXED": "DONE",
    "skipped": "SKIPPED",
    "skipped:": "SKIPPED",
    "UNREAD": "UNREAD",
}
# DECISION:SCOPE — the reconcilers print no word of their own for a fix that
# deletes, so a planned line is a DELETE when its words are one of the fixes
# they make with a DELETE call (second-round ruling 11): a ruleset or a
# credential outside its scope, and a repo-level copy that shadows the org's.
# A deletion worded otherwise stays a CHANGE.
DELETES = (
    "outside the ruleset's scope",
    "outside the credential's scope",
    "shadows the org value",
)
# A CHANGE waits on the owner's approval; only what the tool did is the tool's.
WHO = {
    "CHANGE": "owner",
    "DELETE": "owner",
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
    "UNREAD": "nobody",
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
    a step's only line without a state is in the step's text instead;
    a reconcile's text counts its lines (``reconciled``).
    A record of a read the caller may not do (UNREAD) is graded unknown.
    ``planned`` marks a dry run: a reconciler's DRIFT is then a pending CHANGE,
    or a DELETE when it deletes.
    A line's leading OK, MISSING, MANUAL, NOTE, DRIFT or FIXED is its state;
    ``needs <file>: missing`` is MISSING; any other line is INFO.
    Each record names ``desired`` and ``observed`` where the step or its line
    holds them (``_step_sides``, ``line_sides``).
    """
    records: list[Record] = []
    for report in reports:
        what = f"{full} {report.step}"
        state = _planned(STEP_STATES[report.state], planned=planned)
        single = report.lines[0] if len(report.lines) == 1 else None
        if single and _line_state(single, planned=planned) != "INFO":
            # Finding 6 of the trial of #86: a line with a state is a record
            # of its own, so the step's text does not repeat it.
            single = None
        text = _step_text(report, single)
        desired, observed = _step_sides(report)
        step_grade = UNKNOWN if state == "UNREAD" else grade
        records.append(Record(what, state, text, desired, observed, step_grade))
        for line in report.lines:
            line_state = _line_state(line, planned=planned)
            if single:
                continue
            line_grade = UNKNOWN if line_state == "UNREAD" else grade
            sides = line_sides(line)
            records.append(Record(what, line_state, line, *sides, line_grade))
    return records


# What a step found, where its state word alone would repeat the state.
STEP_TEXTS = {
    ("exists", "exists"): "present on the forge",
    ("exists", "created"): "created on the forge",
    ("first commit", "present"): "main has commits; not stamped again",
    ("first commit", "stamp missing"): "main has commits; not stamped",
    ("first commit", "wrong stamp"): "main has commits; not stamped again",
    ("first commit", "MANUAL"): "not stamped",
    ("reconcile", "converged"): "every reconciler ran and found nothing to change",
}
# The lines of a planned reconcile that name what it would set, and their nouns.
WOULD_SET = (
    ("will set setting ", "setting"),
    ("will set variable ", "variable"),
    ("needs ", "secret"),
    ("will place protection rule ", "protection rule"),
)


def _step_text(report: StepReport, single: str | None) -> str:
    """
    Return the words of a step's record: what it checked, found or would do.

    Section 5 of the #86 review: never the state word alone.
    A failed step names its first line; a check counts its points;
    a planned reconcile counts the most it would set; a single line follows in brackets.
    """
    if report.state == "FAILED" and report.lines:
        return f"failed: {report.lines[0]}"
    word = STEP_TEXTS.get((report.step, report.state), report.state)
    if report.step == "check" and report.state in ("OK", "MISSING", "MANUAL"):
        word = _points(report)
    if report.step == "reconcile" and report.state != "would reconcile":
        counted = reconciled(report.lines)
        if counted:
            return counted
    if report.state == "would reconcile":
        counts = [
            _counted(sum(line.startswith(start) for line in report.lines), noun)
            for start, noun in WOULD_SET
        ]
        named = [count for count in counts if count]
        # Finding 3 of #137: a new repository holds some of these by default,
        # so the plan names the most it would set.
        if len(named) == 1:
            return f"would set up to {named[0]}"
        if named:
            return f"would set up to {', '.join(named[:-1])} and {named[-1]}"
    return f"{word} ({single})" if single else word


# A check line's leading word that makes it a point: FIXED is a write this run
# granted that the forge did not show yet (``granted``).
POINTS = ("OK", "FIXED", "MISSING", "MANUAL", "NOTE")


def _points(report: StepReport) -> str:
    """
    Count the points of a check that is OK, MISSING or MANUAL, as words.

    Finding 4 of #137: every point counts, its NOTEs too,
    e.g. "all 3 points hold", "2 of 3 points hold; 1 is a NOTE",
    "1 of 3 points missing".
    """
    points = [line.split()[0] for line in report.lines if line.split()]
    points = [point for point in points if point in POINTS]
    if report.state != "OK":
        whose = "missing" if report.state == "MISSING" else "for a person to do"
        return f"{points.count(report.state)} of {len(points)} points {whose}"
    notes = points.count("NOTE")
    if not notes:
        return f"all {len(points)} points hold"
    held = len(points) - notes
    noted = "1 is a NOTE" if notes == 1 else f"{notes} are NOTEs"
    return f"{held} of {len(points)} points hold; {noted}"


# A reconciler line's leading word that counts in the reconcile's summary,
# and how the summary words the count (findings 4 and 6 of the trial of #86).
COUNTED = {
    "FIXED": "changed {}",
    "DRIFT": "{} to change",
    "MANUAL": "{} for a person to do",
    "UNREAD": "{} not read",
}


def reconciled(lines: list[str]) -> str:
    """
    Count a reconcile's lines per leading word and reconciler, as words.

    One part per word of ``COUNTED``, in the order the lines name them,
    e.g. "changed 2 settings and 1 credential; 1 setting to change".
    Empty when no line counts.
    A reconciler's line is ``<reconciler>: <its line>``; the reconcilers' names
    are plural nouns (settings, rulesets, credentials, collaborators).
    """
    counts: dict[str, dict[str, int]] = {}
    for line in lines:
        reconciler, _, words = line.partition(": ")
        word = words.split()[0] if words.split() else ""
        if word in COUNTED:
            per = counts.setdefault(word, {})
            per[reconciler] = per.get(reconciler, 0) + 1
    parts = []
    for word, per in counts.items():
        named = [
            _counted(count, reconciler.removesuffix("s"))
            for reconciler, count in per.items()
        ]
        joined = named[-1]
        if len(named) > 1:
            joined = f"{', '.join(named[:-1])} and {named[-1]}"
        parts.append(COUNTED[word].format(joined))
    return "; ".join(parts)


def _counted(count: int, noun: str) -> str:
    """``count`` of ``noun``, as words; empty for none."""
    if not count:
        return ""
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _step_sides(report: StepReport) -> tuple[str | None, str | None]:
    """
    Return what config desires of a step and what was observed.

    The repository's existence and its first commit name both sides;
    any other step names its state word as what was observed.
    """
    first = report.lines[0] if report.lines else ""
    if report.step == "exists":
        seen = first.split(":")[0] if first.startswith("not visible") else None
        found = "present" if report.state in ("exists", "created") else seen
        return "present", found or report.state
    if report.step == "first commit" and first.startswith("at "):
        stamp = f"main from the template {first}"
        return stamp, stamp if report.state == "stamped" else "no main"
    return None, report.state


# The shapes of the lines whose words name both sides: the check's (checks.py)
# and the reconcilers' (their apply descriptions), each with what it means.
Sides = Callable[[re.Match[str]], tuple[str, str]]
SIDES: tuple[tuple[re.Pattern[str], Sides], ...] = (
    (
        re.compile(r"has '(?P<o>.*)', config wants '(?P<d>.*)'"),
        lambda m: (m["d"], m["o"]),
    ),
    (
        re.compile(r": (?P<o>[^,:]+), declared (?P<d>\S+)$"),
        lambda m: (m["d"], m["o"]),
    ),
    (re.compile(r"^needs .+: (?P<o>missing|present)$"), lambda m: ("present", m["o"])),
    (re.compile(r": missing$"), lambda m: ("present", "absent")),
    (
        re.compile(r": differs from the canonical body$"),
        lambda m: ("the canonical body", "another body"),
    ),
    (
        re.compile(r"\S+ is (?P<o>private|public)(: the entry says (?P<d>\w+))?$"),
        lambda m: (m["d"] or m["o"], m["o"]),
    ),
    (
        re.compile(r"default branch is (?P<o>\S+?)(: it should be (?P<d>\S+))?$"),
        lambda m: (m["d"] or m["o"], m["o"]),
    ),
    (
        re.compile(r"has ruleset \S+(?P<gap>: it is not there)?$"),
        lambda m: ("present", "absent" if m["gap"] else "present"),
    ),
    (
        re.compile(
            r"\S+ has (?P<o>\S+) on \S+"
            r"(: it needs (?P<d>\w+)|: write granted in this run)?$"
        ),
        lambda m: (m["d"] or "write", m["o"]),
    ),
)


def line_sides(line: str) -> tuple[str | None, str | None]:
    """
    Return what config desires and what was observed, as ``line`` words them.

    None and None for a line whose words name neither.
    """
    words = line.removesuffix(" (would fix)")
    for pattern, sides in SIDES:
        found = pattern.search(words)
        if found:
            return sides(found)
    return None, None


def exit_code(grade: str, records: list[Record]) -> int:
    """
    Return the exit code of a report of ``grade`` with ``records``.

    1 when any record's state is in ``ACT``; else 0 when ``grade`` is verified
    and nothing went unread; else 3.
    """
    if any(record.state in ACT for record in records):
        return 1
    unread = any(record.state == "UNREAD" for record in records)
    return 0 if grade == VERIFIED and not unread else 3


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
    """A dry run's DRIFT is what the run would change: a CHANGE for the owner."""
    return "CHANGE" if planned and state == "DRIFT" else state


def _line_state(line: str, *, planned: bool) -> str:
    """
    Return the state of one line of a step.

    A reconciler's line is ``<reconciler>: <its line>``;
    the state is the leading word of its line.
    A planned change whose words name a deletion (``DELETES``) is a DELETE.
    """
    words = line.split()
    if line.startswith("needs ") and line.endswith(": missing"):
        return "MISSING"
    for word in words[:2]:
        if word in LINE_STATES:
            state = _planned(LINE_STATES[word], planned=planned)
            if state == "CHANGE" and any(mark in line for mark in DELETES):
                return "DELETE"
            return state
    return "INFO"
