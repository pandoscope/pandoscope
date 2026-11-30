"""
The per-repo steps: bring one repository to its repo entry.

In order: exists, first commit, reconcile, check.
`org init` and `org sync` call `repo_steps` for every entry,
and `status repo` and `apply repo` for one member repository (#77);
no other code performs these steps (#71).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pandoscope.org import forge
from pandoscope.org.forge import Run
from pandoscope.org.plan import Repo
from pandoscope.org.reconcile import Outcome
from pandoscope.org.seed import Stamp, resolve_template_ref, stamp_first_commit

# How the forge refuses a create whose name the owner already holds,
# and a create the caller has no right to (lower case, as matched).
NAME_TAKEN = "name already exists"
NOT_PERMITTED = ("http 403", "not accessible", "permission")


@dataclass(frozen=True)
class StepReport:
    """What one step found and did: the reported ``state`` word and its ``lines``."""

    step: str
    state: str
    lines: list[str] = field(default_factory=list)


def repo_steps(
    owner: str,
    repo: Repo,
    workdir: Path,
    *,
    run: Run,
    stamp: Stamp,
    template_ref: str,
    reconcile: Callable[[Repo], StepReport] | StepReport | None = None,
    check: Callable[[Repo], StepReport] | None = None,
    dry_run: bool = False,
    reconcile_needs: Callable[[Repo], list[str]] | None = None,
    check_needs: Callable[[Repo], list[str]] | None = None,
) -> list[StepReport]:
    """
    Bring ``owner/repo`` to ``repo``, one step at a time; return one report per step.

    ``owner`` is an org or a user account.
    ``template_ref`` is any ref the template's git names: a tag, a branch or a commit.
    ``reconcile`` runs the reconcile step and reports it;
    a StepReport is reported as it is, for a step that cannot run (no meta checkout);
    None leaves the step out, for a caller that reconciles the org as a whole.
    ``check`` runs the check step last; None leaves it out.
    Under ``dry_run``, a repo that does not exist yet is neither reconciled nor checked;
    ``reconcile_needs`` and ``check_needs`` then say, without a forge call,
    what those steps will need of it, and the template ref is still resolved.

    Each step checks state first and acts only when the state differs.
    ``dry_run`` reports every change and makes none.
    A step that fails is reported as FAILED, after the steps already done,
    and stops the run.
    Raises ValueError, before any change, when the template has no ``template_ref``.
    """
    try:
        present = forge.repo_present(owner, repo.name, run)
        stamped = present and repo.stamped
        names = forge.branches(owner, repo.name, run) if stamped else []
    except (RuntimeError, ValueError) as error:
        return [failed("exists", error)]
    # The ref is resolved before the repo is created,
    # so a ref the template lacks leaves no empty repo behind.
    unstamped = repo.stamped and not names
    commit = resolve_template_ref(template_ref, run) if unstamped else None
    if present:
        exists = StepReport("exists", "exists")
    else:
        try:
            exists = _create(owner, repo, run, dry_run=dry_run)
        except RuntimeError as error:
            return [failed("exists", error)]
    if exists.state not in ("exists", "created", "would create"):
        return [exists]
    reports = [exists]
    try:
        reports.append(
            _first_commit(
                owner,
                repo,
                workdir,
                run,
                stamp,
                template_ref,
                names,
                commit,
                dry_run=dry_run,
            )
        )
    except (RuntimeError, ValueError) as error:
        return [*reports, failed("first commit", error)]
    if isinstance(reconcile, StepReport):
        reports.append(reconcile)
    elif reconcile is not None:
        if present or not dry_run:
            try:
                reports.append(reconcile(repo))
            except (RuntimeError, ValueError) as error:
                return [*reports, failed("reconcile", error)]
        else:
            # Its reconcilers would find no repo and read that as converged.
            needs = reconcile_needs(repo) if reconcile_needs else []
            lines = ["the repo does not exist yet", *needs]
            reports.append(StepReport("reconcile", "would reconcile", lines))
    if check is not None:
        reports.append(check_step(repo, check, exists, check_needs))
    return reports


def _create(owner: str, repo: Repo, run: Run, *, dry_run: bool) -> StepReport:
    """
    Create ``owner/repo``, which the caller does not see; report the "exists" step.

    The caller does not see a repo that is absent, or private and unreadable to it,
    so a create that the forge refuses because the name exists is reported as such.
    A create the caller has no right to is MANUAL: the owner creates the repo.
    Raises what ``run`` raises for any other refusal.
    """
    login = forge.caller(run)
    if dry_run:
        unseen = f"not visible to {login}: absent, or private and unreadable"
        return StepReport("exists", "would create", [unseen])
    try:
        forge.create_repo(owner, repo, run)
    except RuntimeError as error:
        said = str(error).lower()
        if any(refusal in said for refusal in NOT_PERMITTED):
            # Ticket #71: a step the caller has no right to perform is MANUAL;
            # repositories are created under the owner's login only.
            lines = [
                f"{login} may not create repositories under {owner}:"
                f" an owner of {owner} creates {owner}/{repo.name}"
                " (apply repo under that login), then re-run",
                *str(error).splitlines(),
            ]
            return StepReport("exists", "MANUAL", lines)
        if NAME_TAKEN not in said:
            raise
        lines = [
            f"{owner}/{repo.name} exists, but {login} cannot see it:"
            " it is private; get read access to it, or rename the entry",
            *str(error).splitlines(),
        ]
        return StepReport("exists", "FAILED", lines)
    return StepReport("exists", "created")


def failed(step: str, error: Exception) -> StepReport:
    """Report ``step`` as FAILED with what ``error`` says, one line per line of it."""
    lines = [line for line in str(error).splitlines() if line.strip()]
    return StepReport(step, "FAILED", lines)


def check_step(
    repo: Repo,
    check: Callable[[Repo], StepReport],
    exists: StepReport,
    needs: Callable[[Repo], list[str]] | None = None,
) -> StepReport:
    """
    Run ``check`` for ``repo``, unless its ``exists`` step found no repo and made none.

    Returns the check's report, a FAILED one when the check raised,
    or a skipped one, which carries the lines ``needs`` gives.
    """
    if exists.state in ("would create", "MANUAL"):
        lines = ["the repo does not exist yet", *(needs(repo) if needs else [])]
        return StepReport("check", "skipped", lines)
    try:
        return check(repo)
    except (RuntimeError, ValueError) as error:
        return failed("check", error)


def reconcile_report(outcomes: list[Outcome]) -> StepReport:
    """
    Report what the reconcilers did as the "reconcile" step.

    The state is DRIFT when a reconciler that ran did not converge
    and reported anything but MANUAL lines,
    else MANUAL when one did not converge,
    else "incomplete" when a reconciler was skipped,
    else "unread" when a reconciler's read was refused (its only line is UNREAD),
    else "converged": every reconciler ran and exited 0.
    Each line names its reconciler.
    """
    lines: list[str] = []
    for outcome in outcomes:
        if outcome.code == 1 and not outcome.lines:
            lines.append(f"{outcome.name}: exit 1 with no DRIFT or MANUAL line")
        lines += [f"{outcome.name}: {line}" for line in outcome.lines]
    unconverged = [outcome for outcome in outcomes if outcome.code == 1]
    if not unconverged:
        # A skipped reconciler never reads as converged (finding 2 of the #72 review).
        # Whether it fails the run is open question 1 of #71: for now it does not,
        # as before, so "incomplete" is not among the states that exit 1.
        unread = [outcome for outcome in outcomes if _unread(outcome)]
        skipped = any(
            outcome.code is None and outcome not in unread for outcome in outcomes
        )
        if skipped:
            return StepReport("reconcile", "incomplete", lines)
        return StepReport("reconcile", "unread" if unread else "converged", lines)
    if all(_manual_only(outcome) for outcome in unconverged):
        return StepReport("reconcile", "MANUAL", lines)
    return StepReport("reconcile", "DRIFT", lines)


def _unread(outcome: Outcome) -> bool:
    """Whether ``outcome`` is a reconciler whose read was refused."""
    return outcome.code is None and [line.split()[0] for line in outcome.lines] == [
        "UNREAD"
    ]


def _manual_only(outcome: Outcome) -> bool:
    """Whether what keeps ``outcome`` from converging is only someone else's to do."""
    reported = [line.split()[0] for line in outcome.lines]
    return "MANUAL" in reported and "DRIFT" not in reported


def _first_commit(
    owner: str,
    repo: Repo,
    workdir: Path,
    run: Run,
    stamp: Stamp,
    template_ref: str,
    names: list[str],
    commit: str | None,
    *,
    dry_run: bool,
) -> StepReport:
    """
    Make the stamp main's first commit, unless main has commits already.

    ``names`` are the repo's branches; ``commit`` is the full hash
    ``template_ref`` resolved to, None when main has commits.
    A repository with commits but no main is the principal's to sort out:
    stamping it would put an unrelated history beside its own.
    """
    if not repo.stamped:
        return StepReport(
            "first commit", "not stamped", ["a plain entry carries no stamp"]
        )
    if "main" in names:
        return StepReport("first commit", "present")
    if names:
        return StepReport(
            "first commit",
            "MANUAL",
            [
                f"{owner}/{repo.name} has commits on {', '.join(names)}"
                " but no main; not stamped"
            ],
        )
    if commit is None:
        msg = f"no template commit resolved to stamp {owner}/{repo.name} at"
        raise ValueError(msg)
    lines = [f"at {template_ref}, commit {commit}"]
    if dry_run:
        return StepReport("first commit", "would stamp", lines)
    stamp_first_commit(owner, repo, workdir, run, stamp, template_ref, commit)
    return StepReport("first commit", "stamped", lines)
