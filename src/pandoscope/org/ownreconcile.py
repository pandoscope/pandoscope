"""
The reconcile step of a repository, and the run of a config's own scripts (#77).

The step reports what a config's reconcilers did for one repository
(``reconcilers`` says which run). A config repository with its own scripts runs
them with their own confs and their own secrets directory, narrowed with
``SYNC_REPOS=only:<name>`` (ruling 9): nothing is generated and nothing is written
into the secrets directory. A secret that exists is left alone: the credentials
sync never gets ``--force``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from pandoscope.org.checks import PLAN_SETTINGS, setting_limit
from pandoscope.org.member import SECRETS_DIR
from pandoscope.org.orgconf import OrgConf, Rule, read_org_conf, rules_for
from pandoscope.org.plan import Repo
from pandoscope.org.reconcile import (
    REPORTED,
    Exec,
    Outcome,
    require_narrowing,
    run_script,
)
from pandoscope.org.reposync import StepReport, reconcile_report

# Runs a config's reconcilers for one repository, dry or not: one outcome each.
Reconcile = Callable[[Repo, bool], list[Outcome]]
# A config's own scripts in dependency order.
SCRIPTS = (
    ("settings", "sync-gh-repo-settings.sh"),
    ("rulesets", "sync-gh-repo-rulesets.sh"),
    ("credentials", "sync-gh-actions-credentials.sh"),
    ("collaborators", "sync-gh-repo-collaborators.sh"),
)
# What a repository that takes direct pushes is kept out of.
GATED_RULESETS = ("protect-main", "require-ci-ok")
# How meta's reconcilers say, exiting 2, that a read they need was refused
# (scripts/lib/scope.sh, sync_read_refused).
REFUSED_READ = "error: cannot read "
# The lines a member's reconcile reports: those of ``REPORTED``, and a read
# the reconciler was refused (pandoscope/meta#223).
MEMBER_REPORTED = (*REPORTED, "UNREAD")
# A settings line that changes, or would change, one setting of one repository
# (meta's sync-gh-repo-settings.sh: "<repo> <key>: <have>, declared <want>").
SETTING_LINE = re.compile(r"^(DRIFT|FIXED)\s+(?P<repo>\S+) (?P<key>\w+): ")


def own_conf(meta: Path, owner: str) -> OrgConf:
    """
    Return the confs of ``meta``, which must name ``owner`` as their org.

    Raises ValueError when they name another org,
    and what ``orgconf.read_org_conf`` raises.
    """
    conf = read_org_conf(meta)
    if conf.org != owner:
        msg = (
            f"the settings files under {meta / 'scripts'} are org {conf.org!r}'s,"
            f" not {owner!r}'s: a member repository is reconciled"
            " with its own org's settings files, unchanged"
        )
        raise ValueError(msg)
    return conf


def reconcile_own(
    owner: str,
    repo: Repo,
    meta: Path,
    *,
    dry_run: bool,
    exec_: Exec = run_script,
) -> list[Outcome]:
    """
    Run meta's reconcilers with their own confs for ``owner/repo`` only.

    Returns one outcome per reconciler, with its DRIFT, MANUAL, FIXED
    and UNREAD lines.
    A reconciler whose read was refused is not run to an end:
    its outcome has no code and one ``UNREAD`` line naming the read.
    Raises ValueError when ``meta`` cannot narrow a run,
    and RuntimeError naming the script and its output on any other exit
    than 0 or 1.
    """
    require_narrowing(meta)
    env = {"SYNC_REPOS": f"only:{repo.name}"}
    mode = ["--dry-run"] if dry_run else []
    outcomes = []
    for name, script in SCRIPTS:
        # DECISION:SEC — no --force: a secret that exists is left alone (#77);
        # pushing every secret waits for the material check of #75.
        cmd = ["bash", str(meta / "scripts" / script), *mode]
        code, out = exec_(cmd, env)
        refused = [line for line in out.splitlines() if line.startswith(REFUSED_READ)]
        if code == 2 and refused:
            # Ruling 1 of #75 (2026-11-30): a refused read is not a failed step,
            # and names nobody; the report is not verified.
            unread = f"UNREAD {refused[0].removeprefix('error: ')}"
            outcomes.append(Outcome(name, None, [unread]))
            continue
        if code not in (0, 1):
            msg = (
                f"{script} for {owner}/{repo.name} failed (exit {code}): {out.strip()}"
            )
            raise RuntimeError(msg)
        lines = [line for line in out.splitlines() if line.startswith(MEMBER_REPORTED)]
        outcomes.append(Outcome(name, code, lines))
    return outcomes


def undeclared_traits(conf: OrgConf, repo: Repo) -> list[str]:
    """
    Return a MANUAL line for each entry trait the confs would need and do not declare.

    A repository that takes direct pushes needs every conf entry of
    ``GATED_RULESETS`` and of the collaborators' switch variable
    to leave it out.
    """
    if not repo.direct_pushes:
        return []
    gated = [
        rule
        for rule in rules_for(conf, repo.name)
        if (rule.kind == "ruleset" and rule.name in GATED_RULESETS)
        or (rule.kind == "var" and rule.name == conf.switch)
    ]
    return [
        f"MANUAL {repo.name} takes direct pushes, but {rule.conf}"
        f' scopes "{rule.entry}" over it;'
        f" add {repo.name} to that entry's except: list"
        for rule in gated
    ]


def reconcile_step(
    owner: str,
    conf: OrgConf,
    reconcile: Reconcile,
    *,
    dry_run: bool,
    limited: Callable[[Repo], list[str]] = lambda repo: [],
) -> Callable[[Repo], StepReport]:
    """
    Return the reconcile step: ``reconcile``, reported, with ``undeclared_traits``.

    A trait line makes a converged step MANUAL; it never makes one DRIFT.
    A dry run's collaborators sync with nothing to change says so, with its rule.
    ``limited`` names the settings the org's plan does not apply on a repository
    (``checks.plan_settings``): a line that sets one is a NOTE of the plan's limit.
    """

    def step(repo: Repo) -> StepReport:
        outcomes = reconcile(repo, dry_run)
        keys = limited(repo)
        outcomes = [
            plan_limited(f"{owner}/{repo.name}", outcome, keys) for outcome in outcomes
        ]
        if dry_run:
            outcomes = [_said(outcome, conf, repo) for outcome in outcomes]
        report = reconcile_report(outcomes)
        traits = undeclared_traits(conf, repo)
        if not traits:
            return report
        # DECISION:SCOPE — a trait the confs do not declare is the owner's to
        # declare in the settings files, not a divergence of live (ruling 9).
        state = "MANUAL" if report.state == "converged" else report.state
        return StepReport("reconcile", state, [*traits, *report.lines])

    return step


def holds_roles(conf: OrgConf, repo: Repo) -> bool:
    """
    Return whether the collaborators sync holds roles on ``repo``.

    It does only on a private repository whose rules set the switch variable
    (the collaborators' switch). ``collaborator_rule`` and
    ``drift.managed`` both ask this, so what the plan says and what counts
    as drift cannot part (finding 5 of the fourth sonnet review of #86).
    """
    return repo.private and bool(_switched(conf, repo))


def _switched(conf: OrgConf, repo: Repo) -> list[Rule]:
    """Return the rules that set the switch variable on ``repo``."""
    return [
        rule
        for rule in rules_for(conf, repo.name)
        if rule.kind == "var" and rule.name == conf.switch
    ]


def collaborator_rule(conf: OrgConf, repo: Repo) -> str:
    """
    Say which collaborators the collaborators sync holds on ``repo``, and at what.

    It holds roles only where ``holds_roles`` says so.
    """
    switched = _switched(conf, repo)
    if not holds_roles(conf, repo):
        return (
            "none; the collaborators sync holds roles only on"
            f" a private repository that carries {conf.switch}"
        )
    return (
        "every direct non-owner collaborator held at"
        f" {conf.managed_role}; access through membership of {conf.org},"
        " as the agent's, is left as it is"
        f" (the switch {conf.switch}, set here by"
        f' {switched[0].conf}: "{switched[0].entry}")'
    )


def _said(outcome: Outcome, conf: OrgConf, repo: Repo) -> Outcome:
    """
    Return ``outcome``, a collaborators sync with nothing to change saying so.

    Finding 10 (a) of the trial of #86: the plan names the collaborators
    also when there is nothing to change.
    """
    if outcome.name != "collaborators" or outcome.code != 0 or outcome.lines:
        return outcome
    line = f"OK nothing to change; the rule: {collaborator_rule(conf, repo)}"
    return Outcome(outcome.name, 0, [line])


def plan_limited(full: str, outcome: Outcome, keys: list[str]) -> Outcome:
    """
    Return ``outcome`` with each line that sets one of ``keys`` on ``full`` as a NOTE.

    The org's plan does not apply those settings, so a fix of one never takes
    (finding 2 of the trial of #86). A settings run whose only differences
    were such lines has converged.
    """
    name = full.split("/")[1]
    lines = []
    for line in outcome.lines:
        found = SETTING_LINE.match(line)
        if not (found and found["repo"] == name and found["key"] in keys):
            lines.append(line)
            continue
        words = line.split(maxsplit=1)[1].removesuffix(" (would fix)")
        lines.append(f"NOTE {words}; {setting_limit(full, found['key'])}")
    states = [line.split()[0] for line in lines]
    code = outcome.code
    if code == 1 and "DRIFT" not in states and "MANUAL" not in states:
        code = 0
    return Outcome(outcome.name, code, lines)


def needs(
    meta: Path,
    conf: OrgConf,
    holds_rulesets: Callable[[Repo], bool] = lambda repo: True,
) -> Callable[[Repo], list[str]]:
    """
    Return what the reconcile will set and need of a repository it cannot run on yet.

    One line per rule the confs scope over it, in their order, each with its source:
    a setting or variable it will set, a protection rule it will place
    where ``holds_rulesets`` says the plan holds rulesets on the repository,
    where it holds none a NOTE for a setting of ``PLAN_SETTINGS``,
    and a secret file it reads, looked at for existence only;
    the write the org's agent gets, where ``conf`` names one; then the trait lines.
    """

    def needed(repo: Repo) -> list[str]:
        secrets = meta / SECRETS_DIR
        found = {True: "present", False: "missing"}
        held = holds_rulesets(repo)
        lines = []
        for rule in rules_for(conf, repo.name):
            source = f'({rule.conf}: "{rule.entry}")'
            if rule.kind == "secret":
                # DECISION:SEC — existence only: a plan never reads secret material.
                path = secrets / rule.value
                lines.append(f"needs {path}: {found[path.exists()]}")
            elif rule.kind == "setting" and not held and rule.name in PLAN_SETTINGS:
                lines.append(
                    f"NOTE setting {rule.name} = {rule.value} {source} is not applied:"
                    f" {setting_limit(f'{conf.org}/{repo.name}', rule.name)}"
                )
            elif rule.kind == "setting":
                lines.append(f"will set setting {rule.name} = {rule.value} {source}")
            elif rule.kind == "var":
                lines.append(f"will set variable {rule.name} = {rule.value} {source}")
            elif rule.kind == "ruleset" and held:
                lines.append(f"will place protection rule {rule.name} {source}")
        if conf.agent is not None:
            lines.append(
                f"will grant {conf.agent} write, once it is an active member of"
                f" {conf.org} (the org file's agent)"
            )
        return [*lines, *undeclared_traits(conf, repo)]

    return needed
