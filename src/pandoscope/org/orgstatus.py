"""
``status org``: how a whole org stands against its org file.

It never changes anything, neither on the forge nor in local files:
the confs it generates go to a temporary directory.
Its first lines name the org's forge plan and the recorded protection of ``main``;
then one record per org-level item, then each repository as ``status repo``
reports it, with the confs generated from the org file.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pandoscope.org import orgsnapshot
from pandoscope.org.account import Acting
from pandoscope.org.forge import Run, org_repos
from pandoscope.org.member import ORG_FILE, Member
from pandoscope.org.orgconfs import render_confs, write_confs
from pandoscope.org.orgfold import first_commit, fold
from pandoscope.org.orgsecrets import secret_records
from pandoscope.org.orgsection import (
    MERGE_BOT,
    NO_PROTECTION,
    RULESETS,
    OrgSection,
    holds_rulesets,
)
from pandoscope.org.ownreconcile import SCRIPTS
from pandoscope.org.plan import Repo
from pandoscope.org.planfile import read_agent, read_approvers, read_plan, read_section
from pandoscope.org.reconcile import CONTRACT_LINE, Exec
from pandoscope.org.records import NOT_VERIFIED, VERIFIED, Record
from pandoscope.org.releasebot import install_url
from pandoscope.org.reposync import StepReport
from pandoscope.org.snapshot import Difference
from pandoscope.org.status import Report, not_read_names, repo_records


@dataclass(frozen=True)
class OrgConfig:
    """
    An org's config as ``status org`` reads it from the checkout ``meta``.

    ``in_git`` is whether ``meta`` is a git checkout; before the first ``apply org``
    it is the directory ``init org`` wrote, not committed anywhere yet.
    """

    org: str
    meta: Path
    section: OrgSection
    plan: list[Repo]
    agent: str
    approvers: tuple[str, ...]
    in_git: bool


def read_config(meta: Path, git: Run) -> OrgConfig:
    """
    Return the config in ``meta``.

    Raises ValueError for a ``meta`` without ``org.yml``, an org file without
    the org section or the agent, and what ``read_plan`` refuses.
    """
    path = meta / ORG_FILE
    if not path.exists():
        msg = (
            f"{meta} has no {ORG_FILE}:"
            f" `pandoscope init org ORG --meta {meta}` writes an org's first one"
        )
        raise ValueError(msg)
    data = orgsnapshot.read_text(path.read_text())
    org = str(data.get("org"))
    plan = read_plan(path, org)
    section = read_section(path)
    if section is None:
        msg = (
            f"{path} has no org_settings: the org section names the forge plan,"
            " the protection of main, the board, the release bot, the variables"
            " and the secrets; `pandoscope init org` writes one"
        )
        raise ValueError(msg)
    agent = read_agent(path)
    if agent is None:
        msg = f"{path} names no agent; status org needs agent: <login>"
        raise ValueError(msg)
    try:
        git(["git", "-C", str(meta), "rev-parse", "--verify", "HEAD"], None)
        in_git = True
    except RuntimeError:
        in_git = False
    approvers = tuple(read_approvers(path))
    return OrgConfig(org, meta, section, plan, agent, approvers, in_git)


def status_org(
    config: OrgConfig,
    account: Acting,
    *,
    git: Run,
    exec_: Exec,
    workdir: Path,
) -> Report:
    """
    Report how the org of ``config`` stands, read as ``account``.

    Org-level records first: the plan, the protection, the board, the release bot,
    the variables and the secrets, each secret file once; then the drift of the
    org from ``snapshot/org.yml``; then each repository, in the org file's order.
    A reconcile line about a secret whose file is empty is left out:
    the secret's own record names it, once.
    Raises ValueError for an org file that lacks a repository of the live
    listing, and RuntimeError for a read of the forge that fails.
    """
    org, run = config.org, account.run
    require_listed(org, config.plan, config.meta / ORG_FILE, run)
    live = orgsnapshot.take(org, run)
    records = org_records(config, live, account.login)
    records += org_drift(config, live, git)
    first = first_run(config, git)
    missing = [
        record.what.rsplit(" ", 1)[1]
        for record in records
        if record.state == "MISSING" and record.what.startswith(f"{org} secrets ")
    ]
    with tempfile.TemporaryDirectory(prefix="pandoscope-status-org-") as scratch:
        confs = render_confs(org, config.section, config.plan, config.meta)
        conf, env = write_confs(Path(scratch), confs, config.meta)
        env.update(account.env)
        stand_in = no_reconcilers(config.meta)
        unread = [
            record.what.removeprefix(f"{org} ")
            for record in records
            if record.state == "UNREAD"
        ]
        for repo in config.plan:
            member = Member(
                org, repo, config.agent, config.meta, config.plan, config.approvers
            )
            found = repo_records(
                member,
                conf,
                account.login,
                run=run,
                git=git,
                exec_=exec_,
                workdir=workdir / repo.name,
                env=env,
                in_git=config.in_git,
                secrets_once=True,
                reconcile=stand_in,
                first_snapshot=first,
            )
            records += [
                record for record in found if not about_missing(record, missing)
            ]
            records += stamped_by(member, found, run)
            unread += [f"{repo.name} {name}" for name in not_read_names(member, found)]
    return _graded(config, live, fold(org, records), unread)


def org_records(config: OrgConfig, live: dict[str, Any], login: str) -> list[Record]:
    """Return the org-level records of ``config`` against ``live``, as ``login``."""
    org, section = config.org, config.section
    plan = live.get("plan")
    actual = plan if isinstance(plan, str) else None
    records: list[Record] = []
    if isinstance(plan, dict):
        records.append(_unread(f"{org} plan", plan))
    elif actual is None:
        text = f"the forge names {org}'s plan to its owners only; {login} sees none"
        records.append(Record(f"{org} plan", "UNREAD", text, grade="unknown"))
    elif actual != section.plan:
        text = (
            f"{org} is on plan {actual}; {ORG_FILE} records protection"
            f" {section.protection}, chosen for plan {section.plan}:"
            f" check the choice and record plan {actual} in {ORG_FILE}"
        )
        records.append(Record(f"{org} plan", "MANUAL", text, section.plan, actual))
    else:
        records.append(Record(f"{org} plan", "OK", f"on plan {actual}", actual, actual))
    records.append(_protection(config, actual or section.plan))
    variables = live.get("variables")
    records.append(_board(org, section, variables))
    records.append(_release_bot(org, section, live.get("apps")))
    records += _variables(org, section, variables)
    records += secret_records(org, config.meta, section, live.get("secrets"))
    return records


def _protection(config: OrgConfig, plan: str) -> Record:
    """Measure the recorded protection against ``plan``: unsupported is MANUAL."""
    org, section = config.org, config.section
    what = f"{org} protection"
    gated = [repo for repo in config.plan if not repo.direct_pushes]
    if section.protection == NO_PROTECTION:
        text = f"main is not protected: {ORG_FILE} records protection none"
        return Record(what, "NOTE", text, NO_PROTECTION, NO_PROTECTION)
    if section.protection == MERGE_BOT:
        names = [item.name for item in section.variables]
        if "BOT_MERGE_ENABLED" not in names:
            text = (
                "protection merge-bot needs the merge bot's switch:"
                f" declare BOT_MERGE_ENABLED in {ORG_FILE}'s org_settings.variables"
            )
            return Record(what, "MANUAL", text, MERGE_BOT)
        text = f"the merge-bot workflow protects main; plan {plan} holds it"
        return Record(what, "OK", text, MERGE_BOT, MERGE_BOT)
    lacking = [
        repo.name for repo in gated if not holds_rulesets(plan, private=repo.private)
    ]
    if lacking:
        text = (
            f"unsupported: protection rulesets needs rulesets on {', '.join(lacking)},"
            f" and plan {plan} holds none on a private repository:"
            f" move {org} to a paid plan, make them public,"
            f" or record protection merge-bot in {ORG_FILE}"
        )
        return Record(what, "MANUAL", text, RULESETS, "unsupported")
    text = f"rulesets protect main; plan {plan} holds them on every gated repository"
    return Record(what, "OK", text, RULESETS, RULESETS)


def _board(org: str, section: OrgSection, variables: Any) -> Record:
    what = f"{org} board"
    if not _readable(variables):
        return _unread(what, variables)
    held = variables.get("PROJECT_BOARD_URL")
    url = section.board.url
    if url and held == url:
        return Record(what, "OK", f"PROJECT_BOARD_URL holds {url}", url, held)
    if url:
        text = f"would set PROJECT_BOARD_URL to {url}"
        return Record(what, "CHANGE", text, url, held or "absent")
    if held:
        text = (
            f"the forge records board {held}; {ORG_FILE} names board"
            f" {section.board.title!r} without its url: apply adopts it into {ORG_FILE}"
        )
        return Record(what, "CHANGE", text, section.board.title, held)
    text = (
        f"would create the board {section.board.title!r}"
        " and record it in PROJECT_BOARD_URL"
    )
    return Record(what, "CHANGE", text, section.board.title, "absent")


def _release_bot(org: str, section: OrgSection, apps: Any) -> Record:
    what, bot = f"{org} release bot", section.release_bot
    if bot.slug is None and isinstance(apps, list) and bot.name.lower() in apps:
        # The trial of #96 (2026-12-08): the app the old `org release-bot` made
        # was there, and status said apply would create it.
        text = (
            f"the GitHub App {bot.name.lower()} is installed on {org}, but"
            f" {ORG_FILE} does not record it: record its slug and client ID in"
            " org_settings.release_bot and put its key into the secrets directory,"
            " or delete the app on the org's apps page so that apply creates it"
        )
        return Record(what, "MANUAL", text, "recorded", "installed, not recorded")
    if bot.slug is None:
        text = (
            f"would create the GitHub App {bot.name} through the app-manifest flow,"
            f" keep its key in the secrets directory, and write its slug and"
            f" client ID into {ORG_FILE}"
        )
        return Record(what, "CHANGE", text, bot.name, "absent")
    if isinstance(apps, dict):
        return _unread(what, apps)
    if bot.slug in (apps or []):
        return Record(what, "OK", f"{bot.slug} is installed on {org}", "installed")
    text = (
        f"{bot.slug} is not installed on {org}: install it on all repositories,"
        f" {install_url(bot.slug)}"
    )
    return Record(what, "MANUAL", text, "installed", "not installed")


def _variables(org: str, section: OrgSection, variables: Any) -> list[Record]:
    """
    The org-level variables: each one the section scopes at org level, then extras.

    A variable scoped ``only:`` lives on its repositories alone;
    ``all`` and ``except:`` live at org level too.
    """
    if not _readable(variables):
        return [_unread(f"{org} variables", variables)]
    declared = {
        item.name: item.value
        for item in section.variables
        if not item.scope.startswith("only:")
    }
    bot = section.release_bot
    if bot.client_id:
        declared["RELEASE_BOT_CLIENT_ID"] = bot.client_id
    records = []
    for name, value in declared.items():
        what, held = f"{org} variables {name}", variables.get(name)
        if held == value:
            records.append(Record(what, "OK", f"holds {value}", value, held))
        else:
            text = f"would set to {value}"
            records.append(Record(what, "CHANGE", text, value, held or "absent"))
    known = {item.name for item in section.variables}
    known |= {"RELEASE_BOT_CLIENT_ID", "PROJECT_BOARD_URL"}
    for name in sorted(set(variables) - known):
        text = (
            f"on the forge, not declared in {ORG_FILE}: declare it in"
            " org_settings.variables, or delete it on the forge"
        )
        records.append(Record(f"{org} variables {name}", "MANUAL", text))
    return records


def first_run(config: OrgConfig, git: Run) -> bool:
    """Whether the org's config commits no ``snapshot/org.yml`` yet: its first run."""
    if not config.in_git:
        return True
    return orgsnapshot.committed(config.meta, git) is None


def stamped_by(member: Member, records: list[Record], run: Run) -> list[Record]:
    """
    Return a NOTE when ``member``'s main, not stamped again, was not the agent's stamp.

    Only for a repository whose first commit step found main with commits
    (``orgfold.first_commit``).
    """
    present = any(
        record.what == f"{member.full} first commit"
        and record.text.startswith("main has commits")
        for record in records
    )
    if not present:
        return []
    note = first_commit(member.full, member.agent, run)
    return [] if note is None else [note]


def org_drift(config: OrgConfig, live: dict[str, Any], git: Run) -> list[Record]:
    """
    Return the drift of the org from the committed ``snapshot/org.yml``.

    DRIFT where an ``apply org`` writes: a declared variable, a declared secret
    the forge lost, the apps; NOTE elsewhere.
    """
    org = config.org
    committed = orgsnapshot.committed(config.meta, git) if config.in_git else None
    if committed is None:
        text = "no snapshot/org.yml is committed: apply writes the first"
        return [Record(f"{org} snapshot", "INFO", text)]
    found = [
        difference
        for difference in orgsnapshot.differences(committed, live)
        if _readable(live.get(difference.section))
    ]
    records = []
    for difference in found:
        state = "DRIFT" if _managed(config.section, difference) else "NOTE"
        what = f"{org} {difference.section} {difference.key}"
        text = f"the snapshot has {difference.before}, live has {difference.after}"
        before, after = str(difference.before), str(difference.after)
        records.append(Record(what, state, text, before, after))
    return records


def _managed(section: OrgSection, difference: Difference) -> bool:
    names = {item.name for item in section.variables}
    secrets = {item.name for item in section.all_secrets()}
    if difference.section == "variables":
        return difference.key in names or difference.key == "PROJECT_BOARD_URL"
    if difference.section == "secrets":
        return difference.key in secrets and difference.after is None
    return difference.section == "apps"


def _graded(
    config: OrgConfig, live: dict[str, Any], records: list[Record], not_read: list[str]
) -> Report:
    """Grade ``records``: verified, or not verified naming what was not read."""
    org = config.org
    plan = live.get("plan")
    said = plan if isinstance(plan, str) else "not named"
    where = "not committed yet" if not config.in_git else "committed"
    head = (
        f"{org}: plan {said}; protection {config.section.protection}"
        f" (chosen for plan {config.section.plan}); config {config.meta} ({where})"
    )
    if not_read:
        return Report(
            NOT_VERIFIED,
            f"{head}; not read: {', '.join(not_read)}; grade: {NOT_VERIFIED}",
            records,
        )
    return Report(VERIFIED, f"{head}; grade: {VERIFIED}", records)


def no_reconcilers(meta: Path) -> StepReport | None:
    """
    Return the stand-in of a reconcile that cannot run: ``meta`` lacks the reconcilers.

    None when ``meta`` holds them and declares the narrowing contract.
    """
    scripts = meta / "scripts"
    scope = scripts / "lib" / "scope.sh"
    held = all((scripts / script).exists() for _, script in SCRIPTS)
    if held and scope.exists() and CONTRACT_LINE.search(scope.read_text()):
        return None
    line = (
        f"not planned: {meta} holds no reconcilers that narrow a run"
        " (scripts/sync-gh-*.sh, and SYNC_REPOS_CONTRACT=2 in scripts/lib/scope.sh)"
    )
    return StepReport("reconcile", "skipped", [line])


def about_missing(record: Record, missing: list[str]) -> bool:
    """Whether ``record`` is a reconciler's line about a secret whose file is empty."""
    return (
        record.what.endswith(" reconcile")
        and "credentials:" in record.text
        and record.state in ("MANUAL", "MISSING")
        and any(name in record.text for name in missing)
    )


def _readable(section: Any) -> bool:
    return isinstance(section, dict) and "unreadable" not in section


def _unread(what: str, section: Any) -> Record:
    reason = section.get("unreadable") if isinstance(section, dict) else section
    return Record(what, "UNREAD", f"not read: {reason}", grade="unknown")


def require_listed(org: str, plan: list[Repo], path: Path, run: Run) -> None:
    """
    Refuse an org file that does not list every repository of ``org``'s live listing.

    No command reads a partial org file as the whole org (#77).
    Raises ValueError naming the file and every repository it lacks,
    and what ``run`` raises.
    """
    planned = {repo.name.lower() for repo in plan}
    unlisted = [name for name in org_repos(org, run) if name.lower() not in planned]
    if unlisted:
        msg = (
            f"{path} does not list every repository of org={org!r}:"
            f" it lacks {unlisted}; an org file is the whole org"
        )
        raise ValueError(msg)
