"""The writes of ``apply org``, in order, each read back (rulings 3 to 5 of #96)."""

from __future__ import annotations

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
from pandoscope.org.member import ORG_FILE
from pandoscope.org.orgrun import RepoPlan, Source, Tools, confs_of, member_of
from pandoscope.org.orgstatus import (
    OrgConfig,
    about_missing,
    no_reconcilers,
    read_config,
)
from pandoscope.org.orgwrites import (
    board,
    read_back,
    record_in_org_file,
    write_org_level,
)
from pandoscope.org.ownreconcile import SECRETS_DIR
from pandoscope.org.records import Record, from_steps
from pandoscope.org.reposync import StepReport
from pandoscope.org.signer import Signer


def write_all(
    config: OrgConfig,
    account: Acting,
    tools: Tools,
    source: Source,
    org_recs: list[Record],
    repos: list[RepoPlan],
    signer: Record | Signer | None,
) -> tuple[list[Record], dict[str, list[StepReport]]]:
    """
    Make the writes, in order; return their records, each read back, and the steps.

    The steps are each repository's, by name, as its snapshot names them.
    A step that fails stops the run, and a SKIPPED record names what it did
    not reach.
    """
    org, run, meta = config.org, account.run, config.meta
    stamps = tools.workdir / "stamps"
    written: list[Record] = []
    if any(r.what == f"{org} release bot" and r.state == "CHANGE" for r in org_recs):
        name = config.section.release_bot.name
        bot = tools.create_bot(org, name, meta / SECRETS_DIR)
        record_in_org_file(meta / ORG_FILE, bot=bot)
        text = (
            f"created the GitHub App {bot['slug']} (client ID {bot['client_id']}),"
            f" its key in {meta / SECRETS_DIR}; recorded in {ORG_FILE}"
        )
        written.append(Record(f"{org} release bot", "DONE", text, name, bot["slug"]))
    if any(r.what == f"{org} board" and r.state == "CHANGE" for r in org_recs):
        url, record = board(org, config.section, run)
        if config.section.board.url is None:
            record_in_org_file(meta / ORG_FILE, board_url=url)
        written.append(record)
    config = read_config(meta, tools.git)
    conf, env = confs_of(config, account, tools.workdir / "applied")
    results: list[Record] = []
    done: dict[str, list[StepReport]] = {}
    order = [item.member.repo.name for item in repos]
    if source.commit is None:
        assert isinstance(signer, Signer)  # noqa: S101 - _refusal gave the signer
        steps = apply_steps(
            member_of(config, CONFIG),
            run=run,
            git=tools.git,
            exec_=tools.exec_,
            stamp=tools.stamp,
            workdir=stamps,
            conf=conf,
            env=env,
            stamp_only=True,
        )
        done[CONFIG] = steps
        results += from_steps(f"{org}/{CONFIG}", steps, planned=False)
        if any(step.state == "FAILED" for step in steps):
            return [*written, *results, _unreached(org, order[1:])], done
        paths = config_paths([])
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
        org, config.section, config.plan, _live(org, run), meta, run
    )
    after = orgsnapshot.take(org, run)
    written = read_back(org, config.section, written, after)
    for index, name in enumerate(order):
        member = member_of(config, name)
        steps = apply_steps(
            member,
            run=run,
            git=tools.git,
            exec_=tools.exec_,
            stamp=tools.stamp,
            workdir=stamps,
            conf=conf,
            env=env,
            stand_in=no_reconcilers(meta),
        )
        if source.commit is None and name == CONFIG:
            steps = [step for step in steps if step.step in ("reconcile", "check")]
        done[name] = [*done.get(name, []), *steps]
        found = from_steps(member.full, steps, planned=False)
        found = [
            record for record in found if not about_missing(record, _missing(org_recs))
        ]
        live = snapshot.take(org, name, run)
        results += [*unread_records(member, live), *untaken(found, live, name)]
        if any(step.state == "FAILED" for step in steps):
            return [*written, *results, _unreached(org, order[index + 1 :])], done
    return [*written, *results], done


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
