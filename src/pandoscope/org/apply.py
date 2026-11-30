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

from pandoscope.org import forge, snapshot
from pandoscope.org.checks import check_repo
from pandoscope.org.drift import drift_records
from pandoscope.org.forge import Run
from pandoscope.org.member import Member, config_commit, uncommitted
from pandoscope.org.ownreconcile import own_conf, reconcile_step
from pandoscope.org.reconcile import Exec
from pandoscope.org.records import VERIFIED, Record, exit_code, from_steps
from pandoscope.org.reposync import StepReport, repo_steps
from pandoscope.org.seed import Stamp
from pandoscope.org.status import plan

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
    meta, name, full = member.meta, member.repo.name, member.full
    dirty = uncommitted(meta, git)
    if dirty:
        msg = (
            f"the config checkout {meta} has uncommitted changes;"
            f" apply applies committed config only: {dirty}"
        )
        raise ValueError(msg)
    commit = config_commit(meta, git)
    conf = own_conf(meta, member.org)
    head = f"{full}: member of {member.org}; applies config {commit.sha} of {meta}"
    if not commit.on_default:
        head += (
            f"; {commit.sha[:12]} is not on the default branch {commit.default_branch}"
        )
    show(head, [])
    login = forge.caller(run)
    at = now().strftime("%Y-%m-%dT%H:%M:%SZ")
    live = snapshot.take(member.org, name, run)
    found = snapshot.differences(snapshot.committed(meta, name, git), live)
    drift = drift_records(conf, member, found)
    if any(record.state == "DRIFT" for record in drift):
        # Ruling 7: refuse before any write, and deliver the snapshot with it.
        taken = {"by": "refusal", "config": commit.sha, "at": at, "login": login}
        path = snapshot.write(meta, name, live, {**taken, "steps": []})
        refused = Record(
            full,
            "INFO",
            "refused before any write: live differs from the committed snapshot"
            " in what this run would write; the snapshot now holds what live holds:"
            " review its diff, commit it, then run apply again",
        )
        message = _message(f"{full} as found on live, which drifted", drift)
        show("refused", [*drift, refused, _ready(meta, path, message, git)])
        return 1
    planned = plan(
        member, run=run, exec_=exec_, template_ref=template_ref, workdir=workdir
    )
    shown = [*drift, *from_steps(full, planned, planned=True)]
    changes = any(record.state == "CHANGE" for record in shown)
    if any(record.state == "FAILED" for record in shown):
        show("plan", shown)
        return 1
    if changes and confirm is None:
        approval = Record(
            full,
            "APPROVAL",
            "approval needed: apply writes to live only after the owner approves"
            " this plan at a terminal; run it there. An agent is never prompted",
        )
        show("plan", [*shown, approval])
        return 1
    show("plan", shown)
    if changes and confirm is not None and not confirm():
        show(
            "not approved", [Record(full, "APPROVAL", "not approved: nothing written")]
        )
        return 1
    if not changes:
        if found:
            # Drift that is only notes: record what live holds now.
            taken = {"by": "apply", "config": commit.sha, "at": at, "login": login}
            steps = [f"{report.step} {report.state}" for report in planned]
            path = snapshot.write(meta, name, live, {**taken, "steps": steps})
            message = _message(f"{full} after apply of config {commit.sha[:12]}", drift)
            show("snapshot", [_ready(meta, path, message, git)])
        return exit_code(VERIFIED, shown)
    reports = _apply(
        member,
        run=run,
        exec_=exec_,
        stamp=stamp,
        template_ref=template_ref,
        workdir=workdir,
    )
    result = from_steps(full, reports, planned=False)
    # Second-round findings 1 and 8: the snapshot of what it acted on,
    # also when a step failed, with the steps that ran.
    after = snapshot.take(member.org, name, run)
    steps = [f"{report.step} {report.state}" for report in reports]
    taken = {"by": "apply", "config": commit.sha, "at": at, "login": login}
    path = snapshot.write(meta, name, after, {**taken, "steps": steps})
    message = _message(f"{full} after apply of config {commit.sha[:12]}", result)
    show("result", [*result, _ready(meta, path, message, git)])
    return exit_code(VERIFIED, result)


def _apply(
    member: Member,
    *,
    run: Run,
    exec_: Exec,
    stamp: Stamp,
    template_ref: str,
    workdir: Path,
) -> list[StepReport]:
    """Run the per-repo steps for ``member``, writing to live; return their reports."""
    conf = own_conf(member.meta, member.org)
    return repo_steps(
        member.org,
        member.repo,
        workdir,
        run=run,
        stamp=stamp,
        template_ref=template_ref,
        reconcile=reconcile_step(
            member.org, member.meta, conf, dry_run=False, exec_=exec_
        ),
        check=lambda entry: check_repo(member.org, entry, member.agent, run),
    )


def _message(subject: str, records: list[Record]) -> str:
    """The snapshot commit's message: its subject, then one line per record."""
    lines = [f"  {record.state} {record.what}: {record.text}" for record in records]
    body = "\n".join(lines)
    return f"chore(snapshot): {subject}\n\n{body}\n"


def _ready(meta: Path, path: Path, message: str, git: Run) -> Record:
    """
    Prepare the snapshot's commit: write ``message`` into the git dir of ``meta``.

    Returns the record that names the exact commands that commit it.
    """
    where = git(
        ["git", "-C", str(meta), "rev-parse", "--git-path", "pandoscope-snapshot.msg"],
        None,
    ).strip()
    file = Path(where) if Path(where).is_absolute() else meta / where
    file.write_text(message)
    relative = path.relative_to(meta)
    return Record(
        str(relative),
        "INFO",
        "the snapshot is ready to commit:"
        f" git -C {meta} add {relative} && git -C {meta} commit -F {file}",
    )
