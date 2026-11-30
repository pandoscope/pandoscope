"""
`org sync`: each entry's per-repo steps, then the org-wide reconcile.

`org init` is the same run without the check,
and only it creates the board and seeds the secrets dir (#71).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pandoscope.org.forge import Run, org_repos
from pandoscope.org.plan import Repo
from pandoscope.org.reconcile import Outcome
from pandoscope.org.reposync import StepReport, check_step, failed

SyncRepo = Callable[[Repo], list[StepReport]]
Reconcile = Callable[[str, list[Repo]], list[Outcome]]
Check = Callable[[Repo], StepReport]


@dataclass(frozen=True)
class OrgResult:
    """
    Per repo, what its steps reported; per reconciler, its outcome; per repo, its check.

    ``failed`` is the reconcile's FAILED report when it raised.
    """

    repos: dict[str, list[StepReport]]
    outcomes: list[Outcome]
    checks: dict[str, StepReport] = field(default_factory=dict)
    failed: StepReport | None = None


def sync_org(
    org: str,
    plan: list[Repo],
    *,
    sync_repo: SyncRepo,
    reconcile: Reconcile,
    check: Check | None = None,
) -> OrgResult:
    """
    Bring ``org`` to ``plan``: each entry's steps, the org's reconcile, the checks.

    Every repo is synced before the reconcile,
    because the reconcile protects main and the stamp is a direct push to it;
    the check runs last, so it sees what the reconcile placed.
    ``check`` None leaves the checks out.
    A repo a dry run found absent gets a "would reconcile" step of its own,
    because the org's reconcile cannot reach it.
    ``sync_repo``, ``reconcile`` and ``check`` carry ``--dry-run`` in their bindings.
    A failed step stops the run: a repo whose sync reports FAILED
    ends it before the next repo and the reconcile,
    because the reconcile would protect a main its stamp has yet to reach;
    a reconcile that raises is reported as ``failed`` and nothing is checked.
    Raises what ``sync_repo`` raises.
    """
    # DECISION:SCOPE — no per-repo step is implemented here (#71):
    # creating and stamping a repo is the per-repo steps', checking it is the check's;
    # the reconcile runs once for the org, so each reconciler runs once.
    repos: dict[str, list[StepReport]] = {}
    for repo in plan:
        repos[repo.name] = sync_repo(repo)
        if any(report.state == "FAILED" for report in repos[repo.name]):
            return OrgResult(repos, [])
        if repos[repo.name][0].state == "would create":
            # As the per-repo steps do: the reconcilers filter the live listing,
            # so a repo a dry run found absent is not reconciled, and not converged.
            repos[repo.name].append(
                StepReport(
                    "reconcile", "would reconcile", ["the repo does not exist yet"]
                )
            )
    try:
        outcomes = reconcile(org, plan)
    except (RuntimeError, ValueError) as error:
        return OrgResult(repos, [], failed=failed("reconcile", error))
    checks: dict[str, StepReport] = {}
    if check is not None:
        # the per-repo steps report their exists step first.
        checks = {
            repo.name: check_step(repo, check, repos[repo.name][0]) for repo in plan
        }
    return OrgResult(repos, outcomes, checks)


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
