"""The writes of ``apply org``, in order, each read back (rulings 3 to 5 of #96)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from pandoscope.org import orgsnapshot, snapshot
from pandoscope.org.account import Acting
from pandoscope.org.apply import (
    apply_steps,
    untaken,
)
from pandoscope.org.bootstrap import (
    CONFIG,
    CONFIG_MESSAGE,
    commit_into,
    config_paths,
    url_of,
)
from pandoscope.org.drift import unread_records
from pandoscope.org.forge import Run
from pandoscope.org.member import ORG_FILE, SECRETS_DIR, Member
from pandoscope.org.orgagent import invite
from pandoscope.org.orgpatch import Selection
from pandoscope.org.orgproject import ORG
from pandoscope.org.orgrun import RepoPlan, Source, Tools, member_of, reconcilers_of
from pandoscope.org.orgstatus import (
    OrgConfig,
    about_missing,
    read_config,
)
from pandoscope.org.orgwrites import (
    board,
    read_back,
    record_in_org_file,
    write_org_level,
)
from pandoscope.org.readback import read_back as read_back_repo
from pandoscope.org.reconcilers import Reconcilers
from pandoscope.org.records import Record, from_steps
from pandoscope.org.reposync import StepReport
from pandoscope.org.signer import Signer
from pandoscope.org.snapshotflow import WORKFLOW, tool_pin, workflow_text


def write_all(
    config: OrgConfig,
    account: Acting,
    tools: Tools,
    source: Source,
    org_recs: list[Record],
    repos: list[RepoPlan],
    signer: Record | Signer | None,
    selection: Selection | None = None,
) -> tuple[list[Record], dict[str, list[StepReport]]]:
    """
    Make the writes, in order; return their records, each read back, and the steps.

    ``selection`` drives the writes by the part of the plan the owner staged
    (``orgpatch``): the release bot, the board, each org-level variable and
    secret, and each repository's creation, stamp and fixes only where it is
    chosen; the agent's invitation, which no snapshot shows, never.
    None makes every write of the plan.

    The steps are each repository's, by name, as its snapshot names them.
    A step that fails stops the run, and a SKIPPED record names what it did
    not reach.
    """
    org, run, meta = config.org, account.run, config.meta
    stamps = tools.workdir / "stamps"
    written: list[Record] = []

    def chosen(section: str, key: str | None = None) -> bool:
        return selection is None or selection.has(ORG, section, key)

    if chosen("apps") and any(
        r.what == f"{org} release bot" and r.state == "CHANGE" for r in org_recs
    ):
        name = config.section.release_bot.name
        bot = tools.create_bot(org, name, meta / SECRETS_DIR)
        record_in_org_file(meta / ORG_FILE, bot=bot)
        text = (
            f"created the GitHub App {bot['slug']} (client ID {bot['client_id']}),"
            f" its key in {meta / SECRETS_DIR}; recorded in {ORG_FILE}"
        )
        written.append(Record(f"{org} release bot", "DONE", text, name, bot["slug"]))
    if chosen("variables", "PROJECT_BOARD_URL") and any(
        r.what == f"{org} board" and r.state == "CHANGE" for r in org_recs
    ):
        url, record = board(org, config.section, run)
        if config.section.board.url is None:
            record_in_org_file(meta / ORG_FILE, board_url=url)
        written.append(record)
    if selection is None and any(
        r.what == f"{org} agent" and r.state == "CHANGE" for r in org_recs
    ):
        # The agent joins the org before any repository grants it write.
        written += invite(org, config.agent, run)
    config = read_config(meta, tools.git)
    reconcilers = reconcilers_of(config, account)
    results: list[Record] = []
    done: dict[str, list[StepReport]] = {}
    order = [item.member.repo.name for item in repos]
    if source.commit is None:
        assert isinstance(signer, Signer)  # noqa: S101 - _refusal gave the signer
        steps = apply_steps(
            member_of(config, CONFIG),
            reconcilers,
            run=run,
            git=tools.git,
            stamp=tools.stamp,
            workdir=stamps,
            stamp_only=True,
        )
        done[CONFIG] = steps
        results += from_steps(f"{org}/{CONFIG}", steps, planned=False)
        if any(step.state == "FAILED" for step in steps):
            return [*written, *results, _unreached(org, order[1:])], done
        workflow = meta / WORKFLOW
        workflow.parent.mkdir(parents=True, exist_ok=True)
        workflow.write_text(workflow_text(tool_pin(tools.git)))
        paths = config_paths([WORKFLOW])
        try:
            commit_into(
                org,
                meta,
                paths,
                stamps / CONFIG,
                signer=signer,
                message=CONFIG_MESSAGE,
                run=run,
            )
        except (RuntimeError, ValueError) as error:
            text = f"the config is not committed into {url_of(org)}: {error}"
            failed = Record(f"{org}/{CONFIG} config", "FAILED", text)
            return [*written, *results, failed, _unreached(org, order[1:])], done
        text = (
            f"committed {', '.join(paths)} into {url_of(org)}"
            f" as {signer.login}, signed, and pushed it to main"
        )
        results.append(Record(f"{org}/{CONFIG} config", "DONE", text))
    written += write_org_level(
        org,
        config.section,
        config.plan,
        _live(org, run),
        meta,
        run,
        only=None if selection is None else selection.org_keys(),
    )
    after = orgsnapshot.take(org, run)
    written = read_back(org, config.section, written, after)
    for index, name in enumerate(order):
        if selection is not None and not selection.touches(name):
            continue
        member, chosen_reconcilers = _chosen(config, account, name, selection)
        steps = apply_steps(
            member,
            chosen_reconcilers or reconcilers,
            run=run,
            git=tools.git,
            stamp=tools.stamp,
            workdir=stamps,
        )
        if source.commit is None and name == CONFIG:
            steps = [step for step in steps if step.step in ("reconcile", "check")]
        done[name] = [*done.get(name, []), *steps]
        found = from_steps(member.full, steps, planned=False)
        found = [
            record for record in found if not about_missing(record, _missing(org_recs))
        ]
        live = snapshot.take(org, name, run)
        found = untaken(found, live, name)
        if any(step.state == "FAILED" for step in steps):
            results += [*unread_records(member, live), *found]
            return [*written, *results, _unreached(org, order[index + 1 :])], done
        found = read_back_repo(member, reconcilers, found, run=run)
        results += [*unread_records(member, live), *found]
    return [*written, *results], done


def _chosen(
    config: OrgConfig, account: Acting, name: str, selection: Selection | None
) -> tuple[Member, Reconcilers | None]:
    """
    Return the member ``name`` and its reconcilers, cut to ``selection``.

    A stamp the plan makes and the selection leaves out is not made: the entry
    goes without its answers. None for the reconcilers: the plan's own.
    """
    member = member_of(config, name)
    if selection is None:
        return member, None
    if selection.leaves_stamp(name):
        member = replace(member, repo=replace(member.repo, answers={}))
    plain = reconcilers_of(config, account)
    gate = selection.gate(name, plain.conf)
    return member, reconcilers_of(config, account, gate) if gate else plain


def _live(org: str, run: Run) -> dict[str, Any]:
    return orgsnapshot.take(org, run)


def _missing(org_recs: list[Record]) -> list[str]:
    return [
        r.what.rsplit(" ", 1)[1]
        for r in org_recs
        if r.state == "MISSING" and " secrets " in r.what
    ]


def _unreached(org: str, names: list[str]) -> Record:
    """Say what a run that stopped did not reach (finding 9 of the trial of #96)."""
    if not names:
        text = "the run stopped at the failed step above; every repository was reached"
    else:
        text = (
            f"not reached, the run stopped at the failed step above: {', '.join(names)}"
        )
    return Record(f"{org} run", "SKIPPED", text)
