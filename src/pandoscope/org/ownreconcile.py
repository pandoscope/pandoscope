"""
The reconcile of a member repository with its org's own settings files (#77, ruling 9).

meta's scripts run with their own confs and their own secrets directory,
narrowed with ``SYNC_REPOS=only:<name>``.
Nothing is generated and nothing is written into the secrets directory.
A secret that exists is left alone: the credentials sync never gets ``--force``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from pandoscope.org.orgconf import OrgConf
from pandoscope.org.plan import Repo
from pandoscope.org.reconcile import Exec, Outcome, run_script
from pandoscope.org.reposync import StepReport

# The scripts in dependency order (as ``reconcile.reconcile`` runs them).
SCRIPTS = (
    ("settings", "sync-gh-repo-settings.sh"),
    ("rulesets", "sync-gh-repo-rulesets.sh"),
    ("credentials", "sync-gh-actions-credentials.sh"),
    ("collaborators", "sync-gh-repo-collaborators.sh"),
)
# What a repository that takes direct pushes is kept out of.
GATED_RULESETS = ("protect-main", "require-ci-ok")
# Where meta's credentials sync reads secret material from by default.
SECRETS_DIR = ".secrets"


def own_conf(meta: Path, owner: str) -> OrgConf:
    """
    Return the confs of ``meta``, which must name ``owner`` as their org.

    Raises ValueError when they name another org,
    and what ``orgconf.read_org_conf`` raises.
    """
    raise NotImplementedError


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

    Returns one outcome per reconciler.
    Raises ValueError when ``meta`` cannot narrow a run,
    and RuntimeError naming the script and its output on an exit other than 0 or 1.
    """
    raise NotImplementedError


def undeclared_traits(conf: OrgConf, repo: Repo) -> list[str]:
    """
    Return a MANUAL line for each entry trait the confs would need and do not declare.

    A repository that takes direct pushes needs every conf entry of
    ``GATED_RULESETS`` and of the collaborators' switch variable
    to leave it out.
    """
    raise NotImplementedError


def reconcile_step(
    owner: str,
    meta: Path,
    conf: OrgConf,
    *,
    dry_run: bool,
    exec_: Exec = run_script,
) -> Callable[[Repo], StepReport]:
    """
    Return the reconcile step: ``reconcile_own``, reported, with ``undeclared_traits``.

    A trait line makes a converged step MANUAL; it never makes one DRIFT.
    """
    raise NotImplementedError


def needs(meta: Path, conf: OrgConf) -> Callable[[Repo], list[str]]:
    """
    Return what the reconcile will need of a repository it cannot run on yet.

    One line per secret file the confs read for it,
    looked at for existence only, then the trait lines.
    """
    raise NotImplementedError
