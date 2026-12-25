"""The snapshots ``apply org`` writes: on a refusal for drift, and after its writes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pandoscope.org import orgsnapshot, snapshot
from pandoscope.org.account import Acting
from pandoscope.org.agentcommit import AsAgent, as_agent, commit_command, commit_record
from pandoscope.org.apply import (
    ready,
    ready_onto,
    snapshot_message,
)
from pandoscope.org.bootstrap import (
    CONFIG,
    clone_command,
    commit_into,
    push_commit,
    url_of,
)
from pandoscope.org.member import ORG_FILE, SECRETS_DIR
from pandoscope.org.orgrun import RepoPlan, Source, Tools, config_unstamped
from pandoscope.org.orgstatus import (
    OrgConfig,
    org_drift,
)
from pandoscope.org.records import Record
from pandoscope.org.reposync import StepReport
from pandoscope.org.seed import failed_hooks
from pandoscope.org.signer import agent_signer


def refuse_drift(
    config: OrgConfig,
    account: Acting,
    tools: Tools,
    source: Source,
    live: dict[str, Any],
    repos: list[RepoPlan],
    at: str,
) -> int:
    """
    Refuse on drift anywhere in the org; write the snapshots of live to review.

    Ruling 6 of #96: strict, before any write, whatever this run would write.
    """
    org, meta = config.org, config.meta
    taken = {"by": "refusal", "config": source.sha, "at": at, "login": account.login}
    orgsnapshot.write(meta, org, live, {**taken, "steps": []})
    for item in repos:
        snapshot.write(meta, item.member.repo.name, item.live, {**taken, "steps": []})
    found = [*org_drift(config, live, tools.git, strict=True), *drift_of(repos)]
    drifted = [r for r in found if r.state == "DRIFT"]
    text = (
        "refused before any write: live differs from the committed snapshots"
        " (apply org refuses on drift anywhere in the org); the snapshots now hold"
        " what live holds: review their diff and commit them as the next line says"
    )
    message = snapshot_message(f"{org} as found on live, which drifted", drifted)
    agent = as_agent(meta, config.agent, run=account.run, git=tools.git)
    assert source.commit is not None  # noqa: S101 - no drift without a snapshot
    assert source.pull is not None  # noqa: S101 - set with the commit
    done = ready(
        meta,
        meta / snapshot.SNAPSHOT_DIR,
        message,
        tools.git,
        source.pull,
        source.commit,
        org,
        at,
        agent,
        rerun=True,
    )
    tools.show("refused", [Record(org, "INFO", text), *drifted, done])
    return 1


def drift_of(repos: list[RepoPlan]) -> list[Record]:
    """Return every repository's drift records."""
    return [record for item in repos for record in item.drift]


def snapshots(
    config: OrgConfig,
    account: Acting,
    tools: Tools,
    source: Source,
    at: str,
    done: dict[str, list[StepReport]],
    result: list[Record],
    agent: AsAgent,
    repos: list[RepoPlan],
) -> list[Record]:
    """
    Write the snapshots of what the run acted on; return how they get committed.

    On the bootstrap the tool commits and pushes them into meta itself, as the
    agent, signed; later, a record names the commands that commit the org file
    (where the run recorded the release bot or the board in it) and the
    snapshots onto the config pull request's branch.
    Where the bootstrap, or its finish, would commit into a meta whose main lacks
    its stamp, nothing is written, into ``meta`` neither: an uncommitted
    snapshot would have the next run from a clone refused.
    """
    org, run, meta = config.org, account.run, config.meta
    if (source.commit is None or source.finishing) and config_unstamped(repos):
        return [withheld(config, source)]
    taken = {"by": "apply", "config": source.sha, "at": at, "login": account.login}
    orgsnapshot.write(meta, org, orgsnapshot.take(org, run), {**taken, "steps": []})
    for repo in config.plan:
        steps = [f"{report.step} {report.state}" for report in done.get(repo.name, [])]
        observed = snapshot.take(org, repo.name, run)
        snapshot.write(meta, repo.name, observed, {**taken, "steps": steps})
    message = snapshot_message(
        f"{org} after apply org of config {source.sha[:12]}", result
    )
    if source.commit is None:
        return _bootstrap_snapshots(config, account, tools, message)
    if source.finishing:
        return _finish_snapshots(config, account, tools, message, agent)
    assert source.pull is not None  # noqa: S101 - set with the commit
    records = []
    changed = tools.git(
        ["git", "-C", str(meta), "status", "--porcelain", "--", ORG_FILE], None
    )
    if changed.strip():
        lead = "the org file now records what apply created; commit it first"
        msg = '-m "chore(org): record what apply org created"'
        records.append(
            commit_record(
                ORG_FILE, lead, commit_command(meta, ORG_FILE, agent, msg), agent
            )
        )
    path = meta / snapshot.SNAPSHOT_DIR
    records.append(ready_onto(meta, path, message, tools.git, source.pull, agent))
    return records


def withheld(config: OrgConfig, source: Source) -> Record:
    """
    Say what the bootstrap, or its finish, does not commit into an unstamped meta.

    One line of the plan and of the result: the config and the first snapshots,
    or, on the finish, which ``source`` tells, the first snapshots.
    """
    org = config.org
    if source.finishing:
        what, kept = "snapshot", "the first snapshots are"
    else:
        what = "config"
        kept = f"{ORG_FILE}, the snapshot check and the first snapshots are"
    text = (
        f"{kept} not committed into {url_of(org)}: its main lacks the stamp its"
        " entry declares, so apply writes nothing to it; once it holds its stamp,"
        f" run apply org from {config.meta} again"
    )
    return Record(f"{org}/{CONFIG} {what}", "SKIPPED", text)


def _bootstrap_snapshots(
    config: OrgConfig, account: Acting, tools: Tools, message: str
) -> list[Record]:
    """Commit the first snapshots into meta and say where the config lives now."""
    org, meta = config.org, config.meta
    signer = agent_signer(meta, config.agent, run=account.run, git=tools.git)
    paths = [snapshot.SNAPSHOT_DIR, ORG_FILE]
    try:
        commit_into(
            org,
            meta,
            paths,
            tools.workdir / "stamps" / CONFIG,
            signer=signer,
            message=message,
            run=account.run,
        )
    except (RuntimeError, ValueError) as error:
        failed = Record(f"{org}/{CONFIG} snapshot", "FAILED", _not_committed(error))
        then = "'s main, which finishes the bootstrap and commits the first snapshots"
        return [failed, _next(org, meta, account.login, then)]
    done = Record(
        f"{org}/{CONFIG} snapshot",
        "DONE",
        f"committed the first snapshots into {url_of(org)} as {signer.login},"
        " signed, and pushed them to main",
    )
    return [done, _next(org, meta, account.login, "")]


def _finish_snapshots(
    config: OrgConfig, account: Acting, tools: Tools, message: str, agent: AsAgent
) -> list[Record]:
    """
    Commit the first snapshots onto ``main`` of the owner's clone; push them.

    The finish of a bootstrap (``orgapply._finishes``): the agent's signed
    commit, as the bootstrap's own, made in the clone itself so that it holds
    what it pushed. Where it fails, a record names the hooks that refused it
    and the commands that commit and push the snapshots once that is fixed.
    """
    org, meta = config.org, config.meta
    signer = agent_signer(meta, config.agent, run=account.run, git=tools.git)
    paths = [snapshot.SNAPSHOT_DIR, ORG_FILE]
    try:
        push_commit(org, meta, paths, signer=signer, message=message, run=account.run)
    except (RuntimeError, ValueError) as error:
        failed = Record(f"{org}/{CONFIG} snapshot", "FAILED", _not_committed(error))
        subject = message.splitlines()[0]
        commands = (
            commit_command(meta, " ".join(paths), agent, f'-m "{subject}"')
            + f" && git -C {meta} push origin main"
        )
        lead = "once that is fixed, commit and push them as the org's agent"
        return [failed, commit_record(snapshot.SNAPSHOT_DIR, lead, commands, agent)]
    done = Record(
        f"{org}/{CONFIG} snapshot",
        "DONE",
        f"committed the first snapshots onto main of {meta} as {signer.login},"
        f" signed, and pushed them to {url_of(org)}: the bootstrap is finished;"
        " every later run goes through a config pull request",
    )
    return [done]


def _next(org: str, meta: Path, login: str, then: str) -> Record:
    """
    Where the config lives after the bootstrap, and how to go on from there.

    The clone is made as ``login``, the account the run acted as
    (``bootstrap.clone_command``).
    """
    clone = Path(f"{meta}-clone")
    return Record(
        org,
        "INFO",
        f"next: the config lives in {url_of(org)}:"
        f" `{clone_command(org, login, clone)}"
        f" && mv {meta / SECRETS_DIR} {clone}/`, then run status org and"
        f" apply org from that clone{then}",
    )


def _not_committed(error: Exception) -> str:
    """
    Say in a line why the first snapshots' commit failed: the hooks that refused it.

    Not the whole output, which echoes the commit's command and message
    (finding 4 of the second real run of #96); without a hook's report,
    the output's last lines (``seed.failed_hooks``).
    """
    return (
        f"the first snapshots are not committed: {'; '.join(failed_hooks(str(error)))}"
    )
