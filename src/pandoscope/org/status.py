"""
``status repo``: how a member repository stands against its config (#77).

It never changes anything, neither live nor local files,
goes as far as it can and states its grade in its first line.
In this part it compares config with live by the narrowed dry run;
a run that cannot read live is graded from the snapshot.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pandoscope.org.forge import Run
from pandoscope.org.member import Member
from pandoscope.org.reconcile import Exec
from pandoscope.org.records import Record


@dataclass(frozen=True)
class Report:
    """A report: its grade, its first line and its records."""

    grade: str
    head: str
    records: list[Record]

    @property
    def code(self) -> int:
        """Return the exit code ``records.exit_code`` gives the report."""
        raise NotImplementedError


def status_repo(
    member: Member,
    *,
    run: Run,
    git: Run,
    exec_: Exec,
    template_ref: str,
    workdir: Path,
    now: Callable[[], datetime],
) -> Report:
    """
    Report how ``member`` stands against its config.

    Grades: verified when live was read in this run;
    as of the snapshot when live cannot be read and the snapshot,
    committed, was taken at the end of an apply of the config as it stands;
    unknown otherwise.
    A repository absent from live and from the snapshot is one CHANGE record
    followed by what ``apply`` would do, in order.
    Live drift from the committed snapshot is DRIFT in what the run would write,
    NOTE in anything else.
    Raises what the steps raise, except a failed read of the caller,
    which grades the report from the snapshot.
    """
    raise NotImplementedError
