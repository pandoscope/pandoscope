"""
``status repo``: how a member repository stands against its config (#77).

It never changes anything, neither live nor local files,
goes as far as it can and states its grade in its first line.
In this part it compares config with live by the narrowed dry run;
a run that cannot read live is graded from the snapshot.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from pandoscope.org import forge, snapshot
from pandoscope.org.checks import (
    check_repo,
    holds_rulesets,
    plan_limits,
    plan_settings,
    requirements,
)
from pandoscope.org.drift import (
    drift_records,
    secret_notes,
    unread_records,
    unread_sections,
)
from pandoscope.org.forge import Run
from pandoscope.org.member import (
    ORG_FILE,
    ConfigCommit,
    Member,
    config_commit,
    entry_committed,
)
from pandoscope.org.orgconf import OrgConf
from pandoscope.org.ownreconcile import needs, own_conf, reconcile_step
from pandoscope.org.plan import Repo
from pandoscope.org.reconcile import Exec, require_narrowing
from pandoscope.org.records import (
    AS_OF_SNAPSHOT,
    NOT_VERIFIED,
    STEP_STATES,
    UNKNOWN,
    VERIFIED,
    Record,
    exit_code,
    from_steps,
)
from pandoscope.org.reposync import StepReport, repo_steps

# The per-repo steps, longest first, as a snapshot's ``taken.steps`` names them.
STEP_NAMES = ("first commit", "reconcile", "exists", "check")


@dataclass(frozen=True)
class Report:
    """A report: its grade, its first line and its records."""

    grade: str
    head: str
    records: list[Record]

    @property
    def code(self) -> int:
        """Return the exit code ``records.exit_code`` gives the report."""
        return exit_code(self.grade, self.records)


def status_repo(
    member: Member,
    *,
    run: Run,
    git: Run,
    exec_: Exec,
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
    NOTE in anything else; each secret is a NOTE of its existence and update time.
    A section the caller may not read, or a reconciler whose read was refused,
    is UNREAD and grades the report not verified, naming what was not read.
    Raises ValueError, before any forge call, for a config checkout whose
    reconcilers do not declare the contract (``reconcile.require_narrowing``);
    what the steps raise but a RuntimeError: a failed read of live,
    the caller's or a later one, grades the report from the snapshot.
    """
    commit = config_commit(member.meta, git)
    conf = own_conf(member.meta, member.org)
    require_narrowing(member.meta)
    head = (
        f"{member.full}: member of {member.org}; config {commit.sha} of {member.meta}"
    )
    if not entry_committed(member, git):
        head += f", with the entry in {ORG_FILE} not committed yet"
    try:
        login = forge.caller(run)
        return _against_live(
            member,
            conf,
            head,
            login,
            run=run,
            git=git,
            exec_=exec_,
            workdir=workdir,
        )
    except RuntimeError as error:
        # DECISION:FALLBACK — live cannot be read (no forge credential, offline),
        # or a read fails after the caller lookup (point 3 of #97).
        # What runs instead: the grade comes from the committed snapshot,
        # "as of the snapshot" or "unknown"; the session is told in the first
        # line's grade, in an INFO record naming the failed read, and by exit 3.
        # Tests: test_status.py, test_without_live_*; test_verbs.py,
        # test_a_status_whose_read_fails_after_the_caller_lookup_exits_3.
        return _offline(member, commit, head, error, git, now)


def _against_live(
    member: Member,
    conf: OrgConf,
    head: str,
    login: str,
    *,
    run: Run,
    git: Run,
    exec_: Exec,
    workdir: Path,
) -> Report:
    """
    Report ``member`` against live, read as ``login``; ``head`` starts the first line.

    Raises what the reads raise.
    """
    records = repo_records(
        member, conf, login, run=run, git=git, exec_=exec_, workdir=workdir
    )
    not_read = not_read_names(member, records)
    if not_read:
        # Ruling 1 of #75 (2026-11-30): a partly read run is not verified.
        grade = f"not read: {', '.join(not_read)}; grade: {NOT_VERIFIED}"
        return Report(NOT_VERIFIED, f"{head}; {grade}", records)
    return Report(VERIFIED, f"{head}; grade: {VERIFIED}", records)


def repo_records(
    member: Member,
    conf: OrgConf,
    login: str,
    *,
    run: Run,
    git: Run,
    exec_: Exec,
    workdir: Path,
    env: Mapping[str, str] | None = None,
    in_git: bool = True,
    secrets_once: bool = False,
    reconcile: StepReport | None = None,
    first_snapshot: bool = False,
) -> list[Record]:
    """
    Return the records of ``member`` against live, read as ``login``.

    The drift of live from the committed snapshot (``repo_drift``),
    then what ``apply`` would do.
    ``conf`` and ``env`` are the confs the reconcilers run with
    (None: meta's own, ``plan``); ``in_git`` and ``first_snapshot`` go to
    ``repo_drift``; ``secrets_once`` leaves out each secret
    file a reconcile needs, for a caller that reports them once for the org;
    ``reconcile`` is reported in place of a reconcile that cannot run.
    Raises what the reads raise.
    """
    _, records = repo_drift(
        member, conf, login, run=run, git=git, in_git=in_git, first=first_snapshot
    )
    reports = plan(
        member,
        run=run,
        exec_=exec_,
        workdir=workdir,
        conf=conf,
        env=env,
        secrets_once=secrets_once,
        reconcile=reconcile,
    )
    return records + planned_records(member, reports, records)


def repo_drift(
    member: Member,
    conf: OrgConf,
    login: str,
    *,
    run: Run,
    git: Run,
    in_git: bool = True,
    first: bool = False,
) -> tuple[dict[str, Any], list[Record]]:
    """
    Return live as read for ``member``, and its drift from the committed snapshot.

    ``in_git`` False reads no committed snapshot, for a config not committed yet.
    ``first`` marks an org's first run, before any snapshot is committed:
    a repository live holds and no snapshot names is then one INFO line,
    "no snapshot yet", not drift (finding 3 of the real run of #96).
    Raises what the reads raise.
    """
    name = member.repo.name
    committed = snapshot.committed(member.meta, name, git) if in_git else None
    live = snapshot.take(member.org, name, run)
    records: list[Record] = []
    if not live["present"] and not (committed and committed.get("present")):
        why = forge.unseen(member.org, login, run)
        text = (
            f"absent in the snapshot; not visible to {login} ({why});"
            " config declares it"
        )
        records.append(Record(member.full, "CHANGE", text, "present", "not visible"))
    elif first and committed is None:
        records += unread_records(member, live)
        text = "no snapshot yet: apply writes the first"
        records.append(Record(f"{member.full} snapshot", "INFO", text))
    else:
        # A section that could not be read is UNREAD, not a difference.
        unread = unread_sections(live)
        found = [
            difference
            for difference in snapshot.differences(committed, live)
            if difference.section not in unread
        ]
        records += unread_records(member, live)
        records += drift_records(conf, member, found)
        records += secret_notes(conf, member, live)
    return live, records + _newer_snapshot(member, committed)


def planned_records(
    member: Member, reports: list[StepReport], drift: list[Record]
) -> list[Record]:
    """
    Return the records of ``member``'s planned steps, after its ``drift`` records.

    A repository the drift already called absent is "would create", once.
    """
    planned = from_steps(member.full, reports, planned=True)
    if drift and drift[0].text.startswith("absent in the snapshot"):
        # Section 5 of the #86 review: the first record said it; say it once.
        planned = [
            replace(record, text="would create")
            if record.what == f"{member.full} exists" and record.state == "CHANGE"
            else record
            for record in planned
        ]
    return planned


def _newer_snapshot(member: Member, committed: dict[str, Any] | None) -> list[Record]:
    """
    Say when the working tree holds a snapshot newer than the committed one.

    Status compares live with the committed snapshot (ruling 7), so until
    the snapshot an apply wrote is committed, what that apply set reads as drift.
    """
    current = snapshot.read(member.meta, member.repo.name)
    if current is None or current == committed:
        return []
    taken: dict[str, Any] = current.get("taken") or {}
    before: dict[str, Any] = (committed or {}).get("taken") or {}
    if before and str(taken.get("at")) <= str(before.get("at")):
        return []
    text = (
        "the working tree holds a snapshot newer than the committed one,"
        f" taken {taken.get('at')} by {taken.get('by')}:"
        " status compares live with the committed one;"
        " commit the newer one as that run printed"
    )
    return [Record(f"{member.full} snapshot", "INFO", text)]


def not_read_names(member: Member, records: list[Record]) -> list[str]:
    """
    Name what the run could not read: each section, and each reconciler.

    A reconciler's UNREAD line is ``<reconciler>: UNREAD <the read>``.
    """
    names = []
    for record in records:
        if record.state != "UNREAD":
            continue
        if record.what != f"{member.full} reconcile":
            names.append(record.what.removeprefix(f"{member.full} "))
            continue
        reconciler, _, read = record.text.partition(": UNREAD ")
        if read and " " not in reconciler:
            names.append(f"the {reconciler} reconciler ({read.split(' (')[0]})")
    return names


def plan(
    member: Member,
    *,
    run: Run,
    exec_: Exec,
    workdir: Path,
    conf: OrgConf | None = None,
    env: Mapping[str, str] | None = None,
    secrets_once: bool = False,
    reconcile: StepReport | None = None,
) -> list[StepReport]:
    """
    Return what ``apply`` would do for ``member``: the per-repo steps as a dry run.

    A stamp is planned at the entry's template ref (``Repo.stamp_ref``).
    ``conf`` and ``env`` are the confs the reconcilers run with; None for both
    runs them with meta's own. ``secrets_once`` leaves the secret files
    out of what the reconcile needs. ``reconcile`` is reported in place of a
    reconcile that cannot run.

    The reconcile is meta's own, narrowed to the repository;
    the check runs on a repository that exists.
    Raises what ``repo_steps`` raises.
    """
    conf = conf or own_conf(member.meta, member.org)
    needed = needs(
        member.meta,
        conf,
        lambda entry: holds_rulesets(member.org, entry, run),
    )
    if secrets_once:
        needed = _without_secrets(needed)
    return repo_steps(
        member.org,
        member.repo,
        workdir,
        run=run,
        stamp=_no_stamp,
        template_ref=member.repo.stamp_ref,
        reconcile=reconcile
        or reconcile_step(
            member.org,
            member.meta,
            conf,
            dry_run=True,
            exec_=exec_,
            limited=lambda entry: plan_settings(member.org, entry, run),
            env=env,
        ),
        check=lambda entry: check_repo(member.org, entry, member.agent, run),
        dry_run=True,
        reconcile_needs=needed,
        check_needs=lambda entry: _check_needs(member, entry, run),
    )


def _without_secrets(
    needed: Callable[[Repo], list[str]],
) -> Callable[[Repo], list[str]]:
    """Return ``needed`` without its ``needs <secret file>`` lines."""
    return lambda entry: [
        line for line in needed(entry) if not line.startswith("needs ")
    ]


def _check_needs(member: Member, entry: Repo, run: Run) -> list[str]:
    """
    Return what the check will require of a repository that does not exist yet.

    Rulesets the org's plan cannot hold on it are a NOTE, not a point to check.
    """
    held = holds_rulesets(member.org, entry, run)
    points = requirements(member.org, entry, member.agent, rulesets=held)
    limits = [] if held else plan_limits(member.org, entry)
    return [*(f"will check: {point}" for point in points), *limits]


def _no_stamp(directory: str, data: Any = None, **_: Any) -> None:
    """A dry run never stamps; reaching this is a defect of the dry run."""
    msg = f"a dry run reached the stamp of {directory}"
    raise AssertionError(msg)


def _offline(
    member: Member,
    commit: ConfigCommit,
    head: str,
    error: Exception,
    git: Run,
    now: Callable[[], datetime],
) -> Report:
    """Grade ``member`` from its committed snapshot: live could not be read."""
    reason = str(error).splitlines()[-1].removeprefix("stderr:").strip()
    unread = f"live not read: {reason}"
    taken, why = _snapshot_grade(member, commit, git)
    if taken is None:
        records = [
            Record(member.full, "INFO", unread, grade=UNKNOWN),
            Record(member.full, "INFO", why, grade=UNKNOWN),
        ]
        return Report(UNKNOWN, f"{head}; grade: {UNKNOWN}", records)
    path = f"{snapshot.SNAPSHOT_DIR}/{member.repo.name}.yml"
    last = git(
        ["git", "-C", str(member.meta), "log", "-1", "--format=%H", "--", path], None
    ).strip()
    age = _age(str(taken.get("at")), now())
    records = [Record(member.full, "INFO", unread, grade=AS_OF_SNAPSHOT)]
    for step in taken.get("steps") or []:
        name = next(n for n in STEP_NAMES if str(step).startswith(f"{n} "))
        state = STEP_STATES[str(step).removeprefix(f"{name} ")]
        what = f"{member.full} {name}"
        records.append(Record(what, state, str(step), grade=AS_OF_SNAPSHOT))
    grade = (
        f"snapshot {last}, taken {taken.get('at')} ({age} ago); grade: {AS_OF_SNAPSHOT}"
    )
    return Report(AS_OF_SNAPSHOT, f"{head}; {grade}", records)


def _snapshot_grade(
    member: Member, commit: ConfigCommit, git: Run
) -> tuple[dict[str, Any] | None, str]:
    """
    Return the ``taken`` of a snapshot that grades a report, or None and why not.

    It grades one when it is committed, was taken at the end of an apply,
    and the config, the snapshots aside, is unchanged since that apply.
    """
    meta, name = member.meta, member.repo.name
    data = snapshot.committed(meta, name, git)
    if data is None:
        return None, "no snapshot of the repository is committed in the config"
    path = f"{snapshot.SNAPSHOT_DIR}/{name}.yml"
    dirty = git(["git", "-C", str(meta), "status", "--porcelain", "--", path], None)
    if dirty.strip():
        return None, f"the snapshot has uncommitted changes: {dirty.strip()}"
    taken = data.get("taken")
    if not isinstance(taken, dict) or taken.get("by") != "apply":
        return None, "the snapshot was not taken at the end of an apply"
    applied = str(taken.get("config"))
    try:
        changed = git(
            [
                "git",
                "-C",
                str(meta),
                "diff",
                "--name-only",
                applied,
                commit.sha,
                "--",
                ".",
                f":(exclude){snapshot.SNAPSHOT_DIR}",
            ],
            None,
        ).split()
    except RuntimeError:
        return None, f"the config commit {applied} of the last apply is not here"
    if changed:
        return None, f"config changed since the last apply ({applied}): {changed}"
    return taken, ""


def _age(at: str, now: datetime) -> str:
    """How long ago ``at`` (ISO 8601) was, in days or hours."""
    then = datetime.fromisoformat(at.replace("Z", "+00:00"))
    hours = int((now - then).total_seconds() // 3600)
    return f"{hours // 24} d" if hours >= 48 else f"{hours} h"
