"""
``apply repo``: the only command that writes to live, at the owner's terminal (#77).

In order: refuse a config checkout with uncommitted changes;
refuse on live drift from the committed snapshot, updating the snapshot;
show the plan and ask for approval at a terminal;
run the per-repo steps; take the snapshot of what it acted on.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pandoscope.org.forge import Run
from pandoscope.org.member import Member
from pandoscope.org.reconcile import Exec
from pandoscope.org.records import Record
from pandoscope.org.seed import Stamp

Show = Callable[[str, list[Record]], None]
Confirm = Callable[[], bool]


def apply_repo(
    member: Member,
    *,
    run: Run,
    git: Run,
    exec_: Exec,
    stamp: Stamp,
    template_ref: str,
    workdir: Path,
    confirm: Confirm | None,
    now: Callable[[], datetime],
    show: Show,
) -> int:
    """
    Bring ``member`` to its config on the forge; return the exit code.

    ``show`` receives each phase as it is ready: its first line and its records
    (the refusal, the plan, the result, the snapshot).
    ``confirm`` asks the owner to approve the plan; None means no terminal,
    and the run stops after the plan with an APPROVAL record.
    A plan without a change needs no approval.
    The snapshot is written at the end, also when a step failed,
    with the steps that ran, and its commit message is prepared.
    Raises ValueError, before any forge call, for a config checkout
    with uncommitted changes; and what the steps raise.
    """
    raise NotImplementedError
