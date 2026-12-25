"""
``apply org``: the only org command that writes to live (#96).

In order: the config pull request and its checks as ``apply repo`` reads them,
or, on the bootstrap and on its finish from ``main``, none (``bootstrap``,
``_source``); the org-level records and every
repository's, as ``status org`` makes them; a refusal before any write on any
drift anywhere in the org, with the snapshots updated to review (ruling 6);
on stderr, what the existing release bot lacks of the permissions ``org.yml``
names (``botperms``, #181) and what its installation in the org has not
accepted yet (#186), which changes nothing else;
the plan, org-level first, then each repository; the summary and the one
approval (ruling 7); then the writes: the release bot first (ruling 3), the
board, on the bootstrap meta and its first config commit, the org's variables
and secrets, and every repository's steps, the same guarded steps as
``apply repo`` (``apply.apply_steps``, #71); each read back (ruling 5);
the snapshots last.
"""

from __future__ import annotations

import sys
from pathlib import Path

from pandoscope.org import botperms, orgsnapshot
from pandoscope.org.account import BOARD_SCOPES, Acting, require_scopes
from pandoscope.org.agentcommit import as_agent
from pandoscope.org.apply import require_committed
from pandoscope.org.approval import approve, summary
from pandoscope.org.bootstrap import (
    CONFIG,
    require_bootstrap,
    url_of,
)
from pandoscope.org.configpull import (
    SNAPSHOT_GATE,
    ConfigPull,
    config_pull,
    unchecked,
)
from pandoscope.org.drift import unread_written
from pandoscope.org.forge import Run
from pandoscope.org.member import ORG_FILE, config_commit
from pandoscope.org.orgagent import membership, membership_state
from pandoscope.org.orgfold import fold
from pandoscope.org.orgrun import (
    RepoPlan,
    Source,
    Tools,
    config_unstamped,
    member_of,
    reconcilers_of,
)
from pandoscope.org.orgsnaps import refuse_drift, snapshots, withheld
from pandoscope.org.orgstatus import (
    OrgConfig,
    first_run,
    org_drift,
    org_records,
    plan_line,
    stamped_by,
)
from pandoscope.org.orgwritten import write_all
from pandoscope.org.reconcilers import Reconcilers
from pandoscope.org.records import VERIFIED, Record, exit_code
from pandoscope.org.reposync import WORKFLOW_SCOPE, scope_missing
from pandoscope.org.secretsonce import said_once
from pandoscope.org.signer import Signer, SignerSetup, agent_signer
from pandoscope.org.snapshotflow import WORKFLOW, check_record, tool_pin
from pandoscope.org.status import plan, planned_records, repo_drift


def apply_org(config: OrgConfig, account: Acting, tools: Tools) -> int:
    """
    Bring the org of ``config`` to it on the forge, acting as ``account``.

    Returns the exit code (``records.exit_code``). ``tools.show`` receives each
    phase as it is ready; ``tools.ask`` None means no terminal, and a plan with
    a change stops before any write with an APPROVAL record.
    Raises ValueError, before any forge write, for a config checkout with
    uncommitted changes, a stale branch, a bootstrap
    whose org holds its config already, a plan that creates the board with a
    token that lacks the ``project`` scope; and what the steps raise.
    """
    org, run, meta = config.org, account.run, config.meta
    source = _source(config, account, tools)
    live = orgsnapshot.take(org, run)
    tools.show(plan_line(config, live), [])
    _check_bot(config, run)
    org_recs = org_records(config, live, account.login)
    if creates_board(config, org_recs):
        require_scopes(account, BOARD_SCOPES, "apply org")
    state = membership_state(org, config.agent, run)
    org_recs.append(membership(org, config.agent, state))
    if config.in_git:
        org_recs.append(check_record(org, run, tool_pin(tools.git)))
    drift = (
        [] if source.commit is None else org_drift(config, live, tools.git, strict=True)
    )
    reconcilers = reconcilers_of(config, account)
    conf = reconcilers.conf
    missing = [
        r.what.rsplit(" ", 1)[1]
        for r in org_recs
        if r.state == "MISSING" and r.what.startswith(f"{org} secrets ")
    ]
    first = first_run(config, tools.git)
    repos = [
        _repo_plan(config, repo.name, reconcilers, account, tools, first, missing)
        for repo in config.plan
    ]
    # DECISION:SCOPE — the ruling on #53 names the bootstrap's commits into meta.
    # A finish from main pushes the first snapshots there too, so it holds them back.
    # The run writes the rest of the org, because only meta lacks the stamp.
    if (source.commit is None or source.finishing) and config_unstamped(repos):
        org_recs.append(withheld(config, source))
    elif source.finishing:
        org_recs.append(_finish(config, source))
    at = tools.now().strftime("%Y-%m-%dT%H:%M:%SZ")
    found = [*drift, *(record for item in repos for record in item.drift)]
    if any(record.state == "DRIFT" for record in found):
        return refuse_drift(config, account, tools, source, live, repos, at)
    for item in repos:
        written = unread_written(conf, item.member, item.live)
        if written:
            text = (
                f"refused before any write: this run writes what it could not read"
                f" ({item.member.full}: {', '.join(written)});"
                " run apply as a login that may read it"
            )
            tools.show("refused", [Record(org, "INFO", text)])
            return 3
    shown = fold(org, [*org_recs, *drift, *(r for item in repos for r in item.records)])
    if any(record.state == "FAILED" for record in shown):
        tools.show("plan", shown)
        return 1
    refusal = _refusal(config, repos, run, tools.git, finishing=source.finishing)
    if isinstance(refusal, Record):
        # The reason first, then the plan it refuses (finding 2 of the second
        # real run of #96: the reason stood last, after the whole plan).
        tools.show("refused", [refusal])
        tools.show("plan", shown)
        return 1
    changes = any(record.state in ("CHANGE", "DELETE") for record in shown)
    if changes and source.pull is not None and not source.finishing:
        # Ruling 10 of #96: apply org has no --force, so its reason names none;
        # it stands first, as the refusals above (the third real run of #96).
        assert source.commit is not None  # noqa: S101 - set with the pull
        why, _ = unchecked(source.pull, source.commit.sha, run=run, override=False)
        if why:
            tools.show("refused", [Record(org, "APPROVAL", why)])
            tools.show("plan", shown)
            return 1
    if changes and tools.ask is None:
        text = (
            "approval needed: apply writes to live only after the owner approves"
            " this plan at a terminal; run it there. An agent is never prompted"
        )
        tools.show("plan", [*shown, Record(org, "APPROVAL", text)])
        return 1
    tools.show("plan", shown)
    if changes and tools.ask is not None:
        tools.show("summary", summary(org, shown))
        if not approve(tools.ask, shown):
            text = "not approved: nothing written"
            tools.show("not approved", [Record(org, "APPROVAL", text)])
            return 1
    if not changes and not first:
        return exit_code(VERIFIED, shown)
    agent = as_agent(meta, config.agent, run=run, git=tools.git)
    result, steps = write_all(config, account, tools, source, org_recs, repos, refusal)
    result += snapshots(config, account, tools, source, at, steps, result, agent, repos)
    # Finding 6 of the second real run of #96: the result says the plan's
    # limits once, as the plan does, not in every repository's reconcile and check.
    tools.show("result", fold(org, result))
    # Ruling 4: a missing secret, said once on the plan, still exits 1;
    # so does the agent's step on its invitation to the org.
    kept = [
        r
        for r in org_recs
        if r.state == "MISSING" or (r.what == f"{org} agent" and r.state == "MANUAL")
    ]
    return exit_code(VERIFIED, [*kept, *result])


def _check_bot(config: OrgConfig, run: Run) -> None:
    """
    Print to stderr what the recorded release bot lacks of its permissions.

    That is, what the app lacks of them, and what its installation in the org
    has not accepted yet. Nothing for an app ``org.yml`` does not record yet:
    this run creates it from ``org.yml``.
    Stdout holds the records only, one per line under ``--json``.
    """
    bot = config.section.release_bot
    if bot.slug is None:
        return
    said = botperms.report(config.org, bot.slug, bot.permissions, run)
    if said is not None:
        print(said, file=sys.stderr)


def creates_board(config: OrgConfig, org_recs: list[Record]) -> bool:
    """
    Whether the plan finds or creates the board with ``gh project``.

    True when ``org.yml`` names the board without its URL and the forge records
    none: the write lists the org's projects and creates one where none is
    open, both of which need the ``project`` scope.
    """
    if config.section.board.url is not None:
        return False
    what = f"{config.org} board"
    return any(
        r.what == what and r.state == "CHANGE" and r.observed == "absent"
        for r in org_recs
    )


def _source(config: OrgConfig, account: Acting, tools: Tools) -> Source:
    """Show the first line; return the config's commit and pull request, or neither."""
    org, meta, run = config.org, config.meta, account.run
    if not config.in_git:
        require_bootstrap(org, config.plan, meta, run, login=account.login)
        pin = tool_pin(tools.git)
        tools.show(
            f"{org}: bootstrap from {meta}, which is no git checkout: no config"
            f" repository of {org} holds {ORG_FILE} yet; apply creates {org}/{CONFIG}"
            " first and commits the config into it as the org's agent, signed,"
            f" with {WORKFLOW}, the snapshot check {SNAPSHOT_GATE!r}, which runs"
            f" pandoscope at {pin.how}; then the other repositories; approved at"
            " this terminal only, with no pull-request checks",
            [],
        )
        return Source(None, None)
    require_committed(meta, tools.git)
    commit = config_commit(meta, tools.git)
    member = member_of(config, CONFIG)
    pull = config_pull(member, commit, run=run, git=tools.git)
    if _finishes(config, pull, tools.git):
        _require_forge_main(meta, commit.sha, pull)
        tools.show(
            f"{org}: finishes the bootstrap: no snapshot is committed yet;"
            f" applies config {commit.sha} of {meta}, branch {pull.branch} as the"
            f" forge holds it; approved at this terminal only, with no pull-request"
            f" checks; the first snapshots go to {pull.branch} as the org's agent's"
            " signed commit",
            [],
        )
        return Source(commit, pull, finishing=True)
    head = f"{org}: applies config {commit.sha} of {meta}"
    if pull.url:
        head += f", branch {pull.branch} of pull request {pull.url}"
    else:
        head += f", branch {pull.branch}; no open pull request of {pull.repo} for it"
    tools.show(head, [])
    return Source(commit, pull)


def _finishes(config: OrgConfig, pull: ConfigPull, git: Run) -> bool:
    """
    Whether a run from ``pull``'s branch finishes the bootstrap.

    The rule of the bootstrap (ruling 1 of #96), extended to its unfinished
    state (the third real run of #96: a bootstrap whose first snapshots were
    not committed left an org that only a config pull request could go on
    from, and its merge bot merged that before apply ran): the clone is on the
    default branch, no pull request is open for it, and it commits no
    ``snapshot/org.yml``. Once that file is committed, the normal path applies.
    """
    return (
        pull.number is None
        and pull.default is not None
        and pull.branch == pull.default
        and first_run(config, git)
    )


def _require_forge_main(meta: Path, sha: str, pull: ConfigPull) -> None:
    """
    Refuse a finish from a default branch that holds commits the forge's lacks.

    Its config goes to live with no pull request's checks, so it must be the
    config the forge holds. Raises ValueError naming what to do.
    """
    if sha == pull.newest:
        return
    msg = (
        f"{pull.branch} in {meta} holds commits the forge's {pull.branch} lacks"
        f" ({sha} here, {pull.newest} there): apply finishes the bootstrap only"
        f" from the config the forge holds; reset {pull.branch} to"
        f" origin/{pull.branch}, or open a config pull request for them"
    )
    raise ValueError(msg)


def _finish(config: OrgConfig, source: Source) -> Record:
    """The plan's line for the commit that finishes the bootstrap."""
    assert source.pull is not None  # noqa: S101 - a finish has its pull
    text = (
        f"would commit the first snapshots to {source.pull.branch} of"
        f" {url_of(config.org)} as {config.agent}, signed, and push them:"
        " this run finishes the bootstrap; every later run goes through a config"
        " pull request"
    )
    return Record(f"{config.org} bootstrap", "CHANGE", text, "snapshots", "absent")


def _repo_plan(
    config: OrgConfig,
    name: str,
    reconcilers: Reconcilers,
    account: Acting,
    tools: Tools,
    first: bool,
    missing: list[str],
) -> RepoPlan:
    """Read one repository and plan its steps, as ``status org`` reports them."""
    member, run = member_of(config, name), account.run
    live, drift = repo_drift(
        member,
        reconcilers.conf,
        account.login,
        run=run,
        git=tools.git,
        in_git=config.in_git,
        first=first,
        strict=True,
    )
    planned = plan(
        member,
        reconcilers,
        run=run,
        workdir=tools.workdir / "plan" / name,
        secrets_once=True,
    )
    records = [*drift, *planned_records(member, planned, drift)]
    records = said_once(config.org, records, missing)
    records += stamped_by(member, records, run)
    return RepoPlan(member, live, drift, planned, records)


def _refusal(
    config: OrgConfig,
    repos: list[RepoPlan],
    run: Run,
    git: Run,
    *,
    finishing: bool = False,
) -> Record | Signer | None:
    """
    Return why the plan cannot be written, or the agent that signs its commits.

    A stamp gh's token may not push, and a stamp, bootstrap or finishing commit
    the agent cannot sign, are refused before any write, as ``apply repo``
    refuses them.
    """
    org = config.org
    planned = [report for item in repos for report in item.planned]
    if any(r.step == "first commit" and scope_missing(r.lines) for r in planned):
        text = (
            "refused before any write: the token gh uses lacks the workflow scope"
            f" the stamps' push needs; run {WORKFLOW_SCOPE}, then apply again"
        )
        return Record(org, "INFO", text)
    stamps = any(report.state == "would stamp" for report in planned)
    if not (stamps or finishing or not config.in_git):
        return None
    try:
        return agent_signer(config.meta, config.agent, run=run, git=git)
    except SignerSetup as setup:
        return Record(org, "INFO", f"refused before any write: {setup}")
