"""
Which reconcilers a config runs: pandoscope's own, or the config's own scripts.

A config whose ``org.yml`` has an org section (``org_settings``) is reconciled by
pandoscope itself (``syncrun``), on what ``syncdecl`` declares from that file:
no script, conf or ruleset body in the config repository.
A config repository that carries its own ``scripts/sync-gh-*.sh`` and their confs
and whose ``org.yml`` has no org section keeps running them, narrowed to the
repository (``ownreconcile``): the path Pandoscope's own config repository takes
until it moves its confs' values into ``org.yml``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pandoscope.org import orgsnapshot
from pandoscope.org.forge import Run
from pandoscope.org.member import ORG_FILE, SECRETS_DIR, Member
from pandoscope.org.orgconf import OrgConf, read_org_conf
from pandoscope.org.orgsection import OrgSection
from pandoscope.org.ownreconcile import Reconcile, own_conf, reconcile_own
from pandoscope.org.plan import Repo
from pandoscope.org.planfile import read_section
from pandoscope.org.reconcile import Exec, Outcome, require_narrowing
from pandoscope.org.syncdecl import declared, private
from pandoscope.org.syncrun import Gate, reconcile_repo


@dataclass(frozen=True)
class Reconcilers:
    """What a config's reconcile declares, and how it runs for one repository."""

    conf: OrgConf
    reconcile: Reconcile


def org_reconcilers(
    org: str,
    section: OrgSection,
    plan: list[Repo],
    meta: Path,
    run: Run,
    *,
    agent: str | None = None,
    gate: Gate | None = None,
) -> Reconcilers:
    """
    Return pandoscope's own reconcilers for ``org``, as its org file declares it.

    ``section``, ``plan`` and ``agent`` are the org file's; secret material is
    read from the secrets directory of ``meta``; ``run`` acts on the forge;
    ``gate`` keeps out each fix it refuses (``syncrun.reconcile_repo``).
    """
    conf = declared(org, section, plan, agent=agent)
    secrets = meta / SECRETS_DIR

    def reconcile(repo: Repo, dry_run: bool) -> list[Outcome]:
        return reconcile_repo(
            conf,
            repo,
            run=run,
            private=private(plan),
            secrets=secrets,
            dry_run=dry_run,
            gate=gate,
        )

    return Reconcilers(conf, reconcile)


def member_conf(member: Member) -> OrgConf:
    """
    Return what ``member``'s config declares: from its org section, else its confs.

    Raises what ``planfile.read_section`` and ``ownreconcile.own_conf`` raise.
    """
    section = _section(member.meta)
    if section is None:
        return own_conf(member.meta, member.org)
    return declared(member.org, section, member.plan, agent=member.agent)


def member_reconcilers(member: Member, run: Run, exec_: Exec) -> Reconcilers:
    """
    Return the reconcilers ``member``'s config runs.

    With an org section, pandoscope's own, acting through ``run``; without one,
    the config's scripts, run through ``exec_``.
    Raises, before any forge call, what ``member_conf`` raises, and ValueError for
    scripts that cannot narrow a run (``reconcile.require_narrowing``).
    """
    section = _section(member.meta)
    if section is not None:
        return org_reconcilers(
            member.org, section, member.plan, member.meta, run, agent=member.agent
        )
    conf = own_conf(member.meta, member.org)
    require_narrowing(member.meta)

    def reconcile(repo: Repo, dry_run: bool) -> list[Outcome]:
        return reconcile_own(
            member.org, repo, member.meta, dry_run=dry_run, exec_=exec_
        )

    return Reconcilers(conf, reconcile)


def config_org(meta: Path) -> str:
    """
    Return the org the config checkout ``meta`` is for.

    Its org file names it; a config without one names it in its confs.
    Raises what ``orgconf.read_org_conf`` raises for a config without either.
    """
    path = meta / ORG_FILE
    if path.exists():
        named = orgsnapshot.read_text(path.read_text()).get("org")
        if named:
            return str(named)
    return read_org_conf(meta).org


def _section(meta: Path) -> OrgSection | None:
    """The org section of ``meta``'s org file; None without one or without the file."""
    path = meta / ORG_FILE
    return read_section(path) if path.exists() else None
