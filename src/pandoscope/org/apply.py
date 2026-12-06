"""
``apply repo``: the only command that writes to live, at the owner's terminal (#77).

In order: refuse a config checkout with uncommitted changes,
and a branch that lacks the default branch's newest commit;
refuse on live drift from the committed snapshot, updating the snapshot;
show the plan; refuse to write until every check on the head of the config
pull request whose branch it runs from is green (ruling 2 of #75 and the
principal's fourth ruling there, 2026-11-30), unless the principal forces it,
and ask for approval at a terminal;
run the per-repo steps; take the snapshot of what it acted on,
ready to commit onto the same branch before the pull request merges.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from pandoscope.org import forge, snapshot
from pandoscope.org.checks import check_repo, plan_settings
from pandoscope.org.configpull import ConfigPull, config_pull, unchecked
from pandoscope.org.drift import (
    drift_records,
    unread_records,
    unread_sections,
    unread_written,
)
from pandoscope.org.forge import Run
from pandoscope.org.member import ConfigCommit, Member, config_commit, uncommitted
from pandoscope.org.ownreconcile import own_conf, reconcile_step
from pandoscope.org.reconcile import Exec, require_narrowing
from pandoscope.org.records import VERIFIED, Record, exit_code, from_steps
from pandoscope.org.reposync import (
    WORKFLOW_SCOPE,
    StepReport,
    repo_steps,
    scope_missing,
)
from pandoscope.org.seed import Stamp
from pandoscope.org.signer import (
    AGENT_GITCONFIG,
    SignerSetup,
    agent_email,
    agent_signer,
    signing_config,
)
from pandoscope.org.snapshotbranch import TICKET, snapshot_branch
from pandoscope.org.status import plan

Show = Callable[[str, list[Record]], None]
# A settings reconciler's line for a fix it made, as a record of the reconcile names it.
FIXED_SETTING = re.compile(
    r"^settings: FIXED\s+(?P<repo>\S+) (?P<key>\w+): .*, declared (?P<want>\S+)$"
)
Confirm = Callable[[], bool]
# The git options that make a commit the org's agent's, and what the owner
# has to set up before the agent can sign, None when nothing (``_as_agent``).
AsAgent = tuple[str, str | None]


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
    force: bool = False,
) -> int:
    """
    Bring ``member`` to its config on the forge; return the exit code.

    ``show`` receives each phase as it is ready: its first line and its records
    (the refusal, the plan, the result, the snapshot).
    ``confirm`` asks the owner to approve the plan; None means no terminal,
    and the run stops after the plan with an APPROVAL record.
    A plan with a change also stops there, with an APPROVAL record,
    until every check on the head of the branch's config pull request is green;
    ``force``, the principal's override, lets it go on past checks that are not,
    naming each one. It overrides nothing else and reaches no reconciler.
    A plan without a change needs no approval.
    The snapshot is written at the end, also when a step failed,
    with the steps that ran, and its commit message is prepared;
    a read of live that fails after the writes is a FAILED snapshot, exit 1.
    The commands that commit it make the commit the org's agent's, signed,
    as the stamp is; where the agent's signing is not set up, their record
    is MANUAL and names the setup first.
    A section of live the caller may not read is UNREAD and leaves the exit
    code 3 at best; one this run writes (``drift.unread_written``) refuses
    before any write, with exit 3.
    A plan whose stamp gh's token may not push is refused before any write.
    A plan with a stamp the org's agent cannot author and sign
    (``signer.agent_signer``) is refused the same way, naming what to set up.
    Raises ValueError, before any forge call, for a config checkout
    with uncommitted changes, or whose reconcilers do not declare the contract
    (``reconcile.require_narrowing``); before any write, for a branch that lacks the
    default branch's newest commit; and what the steps raise.
    """
    meta, name, full = member.meta, member.repo.name, member.full
    _require_committed(meta, git)
    commit = config_commit(meta, git)
    conf = own_conf(meta, member.org)
    require_narrowing(meta)
    pull = config_pull(member, commit, run=run, git=git)
    head = f"{full}: member of {member.org}; applies config {commit.sha} of {meta}"
    if pull.url:
        head += f", branch {pull.branch} of pull request {pull.url}"
    else:
        head += f", branch {pull.branch}; no open pull request of {pull.repo} for it"
    show(head, [])
    login = forge.caller(run)
    at = now().strftime("%Y-%m-%dT%H:%M:%SZ")
    live = snapshot.take(member.org, name, run)
    # Ruling 1 of #75: a section that could not be read is UNREAD,
    # not a difference (finding 1 of the mythos review of #86).
    unread = unread_sections(live)
    found = [
        difference
        for difference in snapshot.differences(
            snapshot.committed(meta, name, git), live
        )
        if difference.section not in unread
    ]
    drift = [*unread_records(member, live), *drift_records(conf, member, found)]
    if any(record.state == "DRIFT" for record in drift):
        # Ruling 7: refuse before any write, and deliver the snapshot with it.
        taken = {"by": "refusal", "config": commit.sha, "at": at, "login": login}
        path = snapshot.write(meta, name, live, {**taken, "steps": []})
        refused = Record(
            full,
            "INFO",
            "refused before any write: live differs from the committed snapshot"
            " in what this run would write; the snapshot now holds what live holds:"
            " review its diff and commit it as the next line says",
        )
        message = _message(f"{full} as found on live, which drifted", drift)
        agent = _as_agent(member, run=run, git=git)
        ready = _ready(
            meta, path, message, git, pull, commit, name, at, agent, rerun=True
        )
        show("refused", [*drift, refused, ready])
        return 1
    written = unread_written(conf, member, live)
    if written:
        # A write must not rest on state the run could not read.
        refused = Record(
            full,
            "INFO",
            "refused before any write: this run writes what it could not read"
            f" ({', '.join(written)}); run apply as a login that may read it",
        )
        show("refused", [*drift, refused])
        return 3
    planned = plan(
        member, run=run, exec_=exec_, template_ref=template_ref, workdir=workdir
    )
    shown = [*drift, *from_steps(full, planned, planned=True)]
    changes = any(record.state == "CHANGE" for record in shown)
    if any(record.state == "FAILED" for record in shown):
        show("plan", shown)
        return 1
    if any(
        report.step == "first commit" and scope_missing(report.lines)
        for report in planned
    ):
        # Finding 1 of the trial of #86: the forge would refuse the stamp's push.
        # Only the first commit step carries the push credential's lines: a
        # MANUAL line of another step (an undeclared trait) is no missing scope.
        refused = Record(
            full,
            "INFO",
            "refused before any write: the token gh uses lacks the workflow scope"
            f" the stamp's push needs; run {WORKFLOW_SCOPE}, then apply again",
        )
        show("refused", [*shown, refused])
        return 1
    unsigned = _unsigned(member, planned, run=run, git=git)
    if unsigned is not None:
        show("refused", [*shown, unsigned])
        return 1
    why, red = unchecked(pull, commit.sha, run=run) if changes else (None, [])
    if why and not (force and red):
        show("plan", [*shown, Record(full, "APPROVAL", why)])
        return 1
    # The principal's override of the checks alone: it never reaches a reconciler.
    shown += [
        Record(full, "INFO", f"overridden by --force: check {check}") for check in red
    ]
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
            agent = _as_agent(member, run=run, git=git)
            ready = _ready(meta, path, message, git, pull, commit, name, at, agent)
            show("snapshot", [ready])
            shown = [*shown, ready]
        return exit_code(VERIFIED, shown)
    # Read before the writes, so the only read after them is the snapshot's.
    agent = _as_agent(member, run=run, git=git)
    reports = _apply(
        member,
        run=run,
        git=git,
        exec_=exec_,
        stamp=stamp,
        template_ref=template_ref,
        workdir=workdir,
    )
    result = from_steps(full, reports, planned=False)
    # Second-round findings 1 and 8: the snapshot of what it acted on,
    # also when a step failed, with the steps that ran.
    try:
        after = snapshot.take(member.org, name, run)
    except RuntimeError as error:
        # Point 3 of #97: the writes ran, and live cannot be read after them.
        reason = str(error).splitlines()[-1].removeprefix("stderr:").strip()
        text = f"not taken, the read of live after the run failed: {reason}"
        show("result", [*result, Record(f"{full} snapshot", "FAILED", text)])
        return 1
    result = [*unread_records(member, after), *_untaken(result, after, name)]
    steps = [f"{report.step} {report.state}" for report in reports]
    taken = {"by": "apply", "config": commit.sha, "at": at, "login": login}
    path = snapshot.write(meta, name, after, {**taken, "steps": steps})
    message = _message(f"{full} after apply of config {commit.sha[:12]}", result)
    result = [*result, _ready_onto(meta, path, message, git, pull, agent)]
    show("result", result)
    return exit_code(VERIFIED, result)


def _unsigned(
    member: Member, planned: list[StepReport], *, run: Run, git: Run
) -> Record | None:
    """
    Return the refusal of a plan whose stamp the org's agent cannot sign, else None.

    The ruling on finding 3 of the trial of #86: the agent authors and signs
    the stamp. Finding 4 of the fourth sonnet review of #86: the owner has a step
    to take, so the plan is shown and the refusal names it, as a missing
    workflow scope is refused. A plan without a stamp needs no signer.
    Raises what ``signer.agent_signer`` raises but ``SignerSetup``.
    """
    if not any(report.state == "would stamp" for report in planned):
        return None
    try:
        agent_signer(member.meta, member.agent, run=run, git=git)
    except SignerSetup as setup:
        return Record(member.full, "INFO", f"refused before any write: {setup}")
    return None


def _as_agent(member: Member, *, run: Run, git: Run) -> AsAgent:
    """
    Return the git options that make a commit the org's agent's, and its setup.

    The snapshot commit is the agent's, signed, as the stamp is (the principal,
    2026-12-04): the options name the agent's git config file, its login and
    its noreply address. The setup is what the owner has to do before the agent
    can sign, None when its config file is in place (``signer.signing_config``):
    git skips an include.path that is missing, and would sign as someone else.
    The key is not tried here: the owner runs the commit, and git says so there.
    Raises what ``run`` and ``git`` raise.
    """
    config = (member.meta / AGENT_GITCONFIG).absolute()
    email = agent_email(member.agent, run)
    options = (
        f"-c include.path={config} -c user.name={member.agent} -c user.email={email}"
    )
    try:
        signing_config(member.meta, member.agent, git=git)
    except SignerSetup as setup:
        return options, str(setup)
    return options, None


def _commit_record(what: str, lead: str, commands: str, agent: AsAgent) -> Record:
    """
    Return the record that gives the snapshot's ``commands``, after ``lead``.

    MANUAL, naming the setup first, where the agent cannot sign yet.
    """
    _, setup = agent
    if setup is None:
        return Record(what, "INFO", f"{lead}: {commands}")
    text = f"{lead}, once the org's agent can sign its commit ({setup}): {commands}"
    return Record(what, "MANUAL", text)


def _apply(
    member: Member,
    *,
    run: Run,
    git: Run,
    exec_: Exec,
    stamp: Stamp,
    template_ref: str,
    workdir: Path,
) -> list[StepReport]:
    """
    Run the per-repo steps for ``member``, writing to live; return their reports.

    A stamp is authored and signed by the org's agent (``signer.agent_signer``).
    """
    conf = own_conf(member.meta, member.org)
    return repo_steps(
        member.org,
        member.repo,
        workdir,
        run=run,
        stamp=stamp,
        template_ref=template_ref,
        reconcile=reconcile_step(
            member.org,
            member.meta,
            conf,
            dry_run=False,
            exec_=exec_,
            limited=lambda entry: plan_settings(member.org, entry, run),
        ),
        check=lambda entry: check_repo(member.org, entry, member.agent, run),
        signer=lambda: agent_signer(member.meta, member.agent, run=run, git=git),
    )


def _untaken(records: list[Record], after: dict[str, Any], name: str) -> list[Record]:
    """
    Return ``records``; a fixed setting live does not hold after the run is DRIFT.

    A reconciler says FIXED once the forge accepted the change; the forge may
    keep the old value all the same (finding 2 of the trial of #86).
    A setting the snapshot ``after`` does not hold stays as reported.
    """
    held: dict[str, Any] = after.get("settings") or {}
    out = []
    for record in records:
        found = FIXED_SETTING.match(record.text)
        if not (record.state == "DONE" and found and found["repo"] == name):
            out.append(record)
            continue
        key, want = found["key"], found["want"]
        if key not in held:
            out.append(record)
            continue
        live = held[key]
        have = str(live).lower() if isinstance(live, bool) else str(live)
        if have == want:
            out.append(record)
            continue
        text = (
            f"{record.text}; live has {have} after the run: the forge did not take it"
        )
        out.append(Record(record.what, "DRIFT", text, want, have))
    return out


def _message(subject: str, records: list[Record]) -> str:
    """The snapshot commit's message: its subject, then one line per record."""
    lines = [f"  {record.state} {record.what}: {record.text}" for record in records]
    body = "\n".join(lines)
    return f"chore(snapshot): {subject}\n\n{body}\n"


def _require_committed(meta: Path, git: Run) -> None:
    """
    Refuse a config checkout with uncommitted changes, before any forge call.

    When the only change is a snapshot, the refusal says so:
    it is the snapshot the last apply wrote and asked to commit.
    Raises ValueError for any uncommitted change.
    """
    dirty = uncommitted(meta, git)
    if not dirty:
        return
    every = git(["git", "-C", str(meta), "status", "--porcelain", "-uall"], None)
    paths = [line[3:] for line in every.splitlines() if line.strip()]
    if all(path.startswith(f"{snapshot.SNAPSHOT_DIR}/") for path in paths):
        msg = (
            f"the only uncommitted change in {meta} is {', '.join(paths)},"
            " the snapshot the last apply wrote: commit it as that run printed,"
            " then run apply again"
        )
        raise ValueError(msg)
    msg = (
        f"the config checkout {meta} has uncommitted changes;"
        f" apply applies committed config only: {dirty}"
    )
    raise ValueError(msg)


def _prepare(meta: Path, path: Path, message: str, git: Run) -> tuple[Path, Path]:
    """
    Write the snapshot commit's ``message`` into the git dir of ``meta``.

    Returns the message file and the snapshot's path relative to ``meta``.
    """
    where = git(
        ["git", "-C", str(meta), "rev-parse", "--git-path", "pandoscope-snapshot.msg"],
        None,
    ).strip()
    file = Path(where) if Path(where).is_absolute() else meta / where
    file.write_text(message)
    return file, path.relative_to(meta)


def _ready(
    meta: Path,
    path: Path,
    message: str,
    git: Run,
    pull: ConfigPull,
    commit: ConfigCommit,
    name: str,
    at: str,
    agent: AsAgent,
    *,
    rerun: bool = False,
) -> Record:
    """
    Return the record that says where a snapshot without a config change goes.

    While the config is not merged (an open config pull request, or a branch
    off the default one), onto that branch (finding 7 of the trial of #86);
    once it is, in a pull request of its own.
    ``rerun`` ends the commands with running apply again, as after a refusal.
    """
    if pull.url or not commit.on_default:
        then = "then run apply again" if rerun else None
        return _ready_onto(meta, path, message, git, pull, agent, then)
    return _ready_alone(meta, path, message, git, name, at, agent)


def _ready_onto(
    meta: Path,
    path: Path,
    message: str,
    git: Run,
    pull: ConfigPull,
    agent: AsAgent,
    then: str | None = None,
) -> Record:
    """
    Return the record that commits the snapshot onto the config branch.

    It names the exact commands and, last, ``then``: by default the pull
    request to merge, so the default branch gets the config and the snapshot
    that matches it.
    """
    file, relative = _prepare(meta, path, message, git)
    if then is None and pull.url:
        then = f"then merge pull request {pull.url}"
    if then is None:
        then = f"then open a pull request for {pull.branch}, and merge it"
    commands = (
        f"git -C {meta} add {relative}"
        f" && git -C {meta} {agent[0]} commit -S -F {file}"
        f" && git -C {meta} push origin {pull.branch}; {then}"
    )
    lead = f"the snapshot is ready to commit onto {pull.branch}"
    return _commit_record(str(relative), lead, commands, agent)


def _ready_alone(
    meta: Path,
    path: Path,
    message: str,
    git: Run,
    name: str,
    at: str,
    agent: AsAgent,
) -> Record:
    """
    Return the record that puts a snapshot without a config change in its own PR.

    Once the config has merged, a refusal on drift and a run with only notes
    change no config, so their snapshot goes on a branch of its own
    (``snapshot_branch``), made from the commit checked out, which is the
    default branch's newest: the modified snapshot carries over, and no command
    switches to another commit with it in the working tree.
    """
    file, relative = _prepare(meta, path, message, git)
    branch = snapshot_branch(meta, name, at)
    ticket = ""
    if TICKET in branch:
        ticket = (
            f", {TICKET} being the number of the ticket the pull request references"
        )
    commands = (
        f"git -C {meta} switch -c {branch}"
        f" && git -C {meta} add {relative}"
        f" && git -C {meta} {agent[0]} commit -S -F {file}"
        f" && git -C {meta} push -u origin {branch};"
        f" then open a pull request of its own for it{ticket}, and merge it"
    )
    lead = "the snapshot changes no config, so it goes in a pull request of its own"
    return _commit_record(str(relative), lead, commands, agent)
