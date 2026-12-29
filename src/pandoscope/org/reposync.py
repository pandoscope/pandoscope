"""
The per-repo steps: bring one repository to its repo entry.

In order: exists, first commit, reconcile, check.
`status org` and `apply org` call `repo_steps` for every entry,
and `status repo` and `apply repo` for one member repository (#77, #96);
no other code performs these steps (#71).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pandoscope.org import forge
from pandoscope.org.answers import answers_file, subtemplate
from pandoscope.org.forge import Run
from pandoscope.org.plan import STORES, Repo
from pandoscope.org.reconcile import Outcome
from pandoscope.org.seed import (
    ANSWERS_FILE,
    Stamp,
    resolve_template_ref,
    stamp_first_commit,
)
from pandoscope.org.signer import Signer

# How the forge refuses a create whose name the owner already holds,
# and a create the caller has no right to (lower case, as matched).
NAME_TAKEN = "name already exists"
NOT_PERMITTED = ("http 403", "not accessible", "permission")
# What gives gh's token the scope the stamp's push of workflow files needs.
WORKFLOW_SCOPE = "gh auth refresh -h github.com -s workflow"
# What a step raises when the forge refuses or the input is wrong.
EXPECTED: tuple[type[Exception], ...] = (RuntimeError, ValueError)
# The first commit states of a main that lacks the stamp its entry declares (#53),
# and what the reconcile step says of such a repository.
UNSTAMPED_MAIN = ("stamp missing", "wrong stamp")
LEFT_ALONE = (
    "main lacks the stamp the entry declares, so apply writes nothing to the repository"
)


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
    signer: Callable[[], Signer] | None = None,
) -> list[StepReport]:
    """
    Bring ``owner/repo`` to ``repo``, one step at a time; return one report per step.

    ``owner`` is an org or a user account.
    ``template_ref`` is any ref the template's git names: a tag, a branch or a commit.
    ``reconcile`` runs the reconcile step and reports it;
    a StepReport is reported as it is, for a step that cannot run (no meta checkout);
    None leaves the step out, for a caller that reconciles the org as a whole.
    Where main lacks the stamp the entry declares (``UNSTAMPED_MAIN``),
    ``reconcile`` is not run and the step is reported "skipped".
    ``check`` runs the check step last; None leaves it out.
    Under ``dry_run``, a repo that does not exist yet is neither reconciled nor checked;
    ``reconcile_needs`` and ``check_needs`` then say, without a forge call,
    what those steps will need of it, and the template ref is still resolved.
    ``signer``, where given, names who authors and signs the stamp commit;
    it is asked before anything is written, and only when a stamp is due.

    Each step checks state first and acts only when the state differs.
    ``dry_run`` reports every change and makes none.
    A step that fails is reported as FAILED, after the steps already done,
    and stops the run; once a run that is not dry got past the "exists" step,
    any Exception of a later step is that step's failure.
    Raises ValueError, before any change, when the template has no ``template_ref``,
    and what ``signer`` raises.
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
    scope = push_scope(run) if unstamped else []
    if scope_missing(scope) and not dry_run:
        # Finding 1 of the trial of #86: refuse before the create,
        # so a push the forge would refuse leaves no empty repository behind.
        lines = [f"at {template_ref}, commit {commit}", *scope]
        return [StepReport("first commit", "MANUAL", lines)]
    # The ruling on finding 3 of the trial of #86: a stamp the signer cannot
    # sign is refused before the create, never committed as someone else.
    signed = signer() if signer and unstamped and not dry_run else None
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
    # Finding 2 of the mythos review of #86: a run that writes reports any
    # error of a step from here on as FAILED, so its caller still snapshots
    # the steps that ran; KeyboardInterrupt and SystemExit are no Exception.
    caught = EXPECTED if dry_run else (Exception,)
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
                scope,
                signed,
                dry_run=dry_run,
            )
        )
    except caught as error:
        return [*reports, failed("first commit", error)]
    # DECISION:SCOPE — #53 says apply does not stamp such a main and is silent on
    # the reconcile: apply skips it, so it writes nothing to such a repository,
    # and the dry run skips it too, so status and the plan show no change that
    # apply would not make. The check still runs: it only reads.
    if reconcile is not None and reports[-1].state in UNSTAMPED_MAIN:
        reports.append(StepReport("reconcile", "skipped", [LEFT_ALONE]))
    elif isinstance(reconcile, StepReport):
        reports.append(reconcile)
    elif reconcile is not None:
        if present or not dry_run:
            try:
                reports.append(reconcile(repo))
            except caught as error:
                return [*reports, failed("reconcile", error)]
        else:
            # Its reconcilers would find no repo and read that as converged.
            needs = reconcile_needs(repo) if reconcile_needs else []
            lines = ["the repo does not exist yet", *needs]
            reports.append(StepReport("reconcile", "would reconcile", lines))
    if check is not None:
        reports.append(check_step(repo, check, exists, check_needs, caught))
    return reports


def push_scope(run: Run) -> list[str]:
    """
    Return what the stamp's push needs of gh's token that it may lack, as lines.

    The push writes workflow files, which the forge accepts from an OAuth token
    only with the workflow scope (finding 1 of the trial of #86).
    Empty when the token holds it; one MANUAL line for the owner when it lacks it;
    one NOTE when the token names no scopes.
    Raises what ``run`` raises.
    """
    scopes = forge.token_scopes(run)
    if scopes is None:
        # DECISION:FALLBACK — missing: the scopes of a token that names none
        # (a fine-grained or an app token). In their place the stamp goes on,
        # and a NOTE on the first commit step tells the session that its
        # workflows permission was not read. Test (test_apply.py):
        # test_a_token_that_names_no_scopes_is_a_note_and_the_stamp_goes_on.
        return [
            "NOTE the token gh uses names no OAuth scopes (a fine-grained or an app"
            " token): its permission to push workflow files is not read here"
        ]
    if "workflow" in scopes:
        return []
    return [
        f"MANUAL the token gh uses lacks the workflow scope ({', '.join(scopes)}),"
        f" which the stamp's push of workflow files needs: {WORKFLOW_SCOPE}"
    ]


def scope_missing(lines: list[str]) -> bool:
    """Whether ``lines`` of ``push_scope`` say the token lacks the workflow scope."""
    return any(line.startswith("MANUAL") for line in lines)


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
        unseen = f"not visible to {login}: {forge.unseen(owner, login, run)}"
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
    """
    Report ``step`` as FAILED with what ``error`` says, one line per line of it.

    An error outside ``EXPECTED`` is a fault, not a refusal the forge or the
    input gave, so its first line names its type.
    """
    lines = [line for line in str(error).splitlines() if line.strip()]
    if not isinstance(error, EXPECTED):
        first = lines[0] if lines else ""
        lines = [f"{type(error).__name__}: {first}".rstrip(": "), *lines[1:]]
    return StepReport(step, "FAILED", lines)


def check_step(
    repo: Repo,
    check: Callable[[Repo], StepReport],
    exists: StepReport,
    needs: Callable[[Repo], list[str]] | None = None,
    caught: tuple[type[Exception], ...] = EXPECTED,
) -> StepReport:
    """
    Run ``check`` for ``repo``, unless its ``exists`` step found no repo and made none.

    Returns the check's report, a FAILED one when the check raised one of
    ``caught``, or a skipped one, which carries the lines ``needs`` gives.
    Raises what ``check`` raises outside ``caught``.
    """
    if exists.state in ("would create", "MANUAL"):
        lines = ["the repo does not exist yet", *(needs(repo) if needs else [])]
        return StepReport("check", "skipped", lines)
    try:
        return check(repo)
    except caught as error:
        return failed("check", error)


def reconcile_report(outcomes: list[Outcome]) -> StepReport:
    """
    Report what the reconcilers did as the "reconcile" step.

    The state is DRIFT when a reconciler that ran did not converge
    and reported anything but MANUAL lines,
    else MANUAL when one did not converge,
    else "incomplete" when a reconciler was skipped,
    else "unread" when a reconciler's read was refused
    (it printed UNREAD and no DRIFT or MANUAL line),
    else "converged": every reconciler ran and exited 0.
    Each line names its reconciler.
    """
    lines: list[str] = []
    for outcome in outcomes:
        if outcome.code == 1 and not outcome.lines:
            lines.append(f"{outcome.name}: exit 1 with no DRIFT or MANUAL line")
        lines += [f"{outcome.name}: {line}" for line in outcome.lines]
    unread = [outcome for outcome in outcomes if _unread(outcome)]
    unconverged = [
        outcome for outcome in outcomes if outcome.code == 1 and outcome not in unread
    ]
    if not unconverged:
        # A skipped reconciler never reads as converged (finding 2 of the #72 review).
        # Whether it fails the run is open question 1 of #71: for now it does not,
        # as before, so "incomplete" is not among the states that exit 1.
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
    """
    Whether ``outcome`` is a reconciler whose only gap is a read it was refused.

    It printed an UNREAD line and no DRIFT or MANUAL line (pandoscope/meta#223),
    whatever its exit code; or it stopped on the refused read, with no code.
    """
    reported = [line.split()[0] for line in outcome.lines]
    if "UNREAD" not in reported:
        return False
    return "DRIFT" not in reported and "MANUAL" not in reported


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
    scope: list[str],
    signer: Signer | None,
    *,
    dry_run: bool,
) -> StepReport:
    """
    Make the stamp main's first commit, unless main has commits already.

    A main with commits is read for the stamp it holds (``_main_with_commits``).

    ``names`` are the repo's branches; ``commit`` is the full hash
    ``template_ref`` resolved to, None when main has commits.
    A repository with commits but no main is the principal's to sort out:
    stamping it would put an unrelated history beside its own.
    ``scope`` is what ``push_scope`` said of gh's token: a stamp it would refuse
    is MANUAL, and a NOTE goes with the step.
    """
    if not repo.stamped:
        return StepReport(
            "first commit", "not stamped", ["a plain entry carries no stamp"]
        )
    if "main" in names:
        return _main_with_commits(owner, repo, run)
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
    lines = [f"at {template_ref}, commit {commit}", *scope]
    if scope_missing(scope):
        return StepReport("first commit", "MANUAL", lines)
    if dry_run:
        return StepReport("first commit", "would stamp", lines)
    stamp_first_commit(owner, repo, workdir, run, stamp, template_ref, commit, signer)
    return StepReport("first commit", "stamped", lines)


def _main_with_commits(owner: str, repo: Repo, run: Run) -> StepReport:
    """
    Report the first commit step of ``owner/repo``, whose main has commits.

    "stamp missing" when the default branch holds no answers file,
    so the repository looks managed and is not;
    "wrong stamp" for a store entry whose answers file names another subtemplate
    than its store, or none; else "present". Nothing is written either way.
    Raises what ``answers_file`` and ``subtemplate`` raise.
    """
    # DECISION:SCOPE — #53 asks for a line and names no state for it:
    # "stamp missing" is MISSING, so the run exits 1 for the owner to act,
    # and apply never puts a stamp on a main that has commits.
    answers = answers_file(owner, repo.name, run)
    if answers is None:
        line = (
            f"the stamp of {owner}/{repo.name} is missing:"
            f" its default branch holds no {ANSWERS_FILE}"
        )
        return StepReport("first commit", "stamp missing", [line])
    store = repo.answers.get("agentic_subtemplate")
    if store not in STORES:
        return StepReport("first commit", "present")
    named = subtemplate(owner, repo.name, answers)
    if named == store:
        return StepReport("first commit", "present")
    # DECISION:SCOPE — #53 says such a store "is shown as such" and names no
    # state: MANUAL, because apply cannot stamp it again and the owner has to
    # change the entry's store or the repository.
    said = f"names subtemplate {named!r}" if named else "names no subtemplate"
    line = (
        f"the answers file of {owner}/{repo.name} {said},"
        f" not the entry's store {store!r}"
    )
    return StepReport("first commit", "wrong stamp", [line])
