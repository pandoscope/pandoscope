"""
Run pandoscope's own reconcilers for one repository of an org (#96).

The four run in dependency order, each narrowed to the repository, and each run
is reported as ``ownreconcile.reconcile_own`` reports meta's scripts, so every
caller reads one shape: an outcome per reconciler, with its DRIFT, MANUAL,
FIXED and UNREAD lines.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from pandoscope.org.forge import Run
from pandoscope.org.orgconf import OrgConf
from pandoscope.org.plan import Repo
from pandoscope.org.reconcile import Outcome
from pandoscope.org.rulesetbodies import BODIES
from pandoscope.org.synccollab import sync_collaborators
from pandoscope.org.synccredentials import sync_credentials
from pandoscope.org.syncreport import Result
from pandoscope.org.syncrulesets import sync_rulesets
from pandoscope.org.syncscope import Context
from pandoscope.org.syncsettings import sync_settings

# The lines an outcome keeps, and how a run that stopped on a read says so.
REPORTED = ("DRIFT", "MANUAL", "FIXED", "UNREAD")
REFUSED_READ = "error: cannot read "
Reconciler = Callable[[OrgConf, Context, bool], Result]
# Whether a reconciler's fix, by the reconciler's name, is in the chosen part
# of the plan (``apply org --patch``).
Gate = Callable[[str, str], bool]


def _settings(conf: OrgConf, ctx: Context, dry_run: bool) -> Result:
    return sync_settings(conf, ctx, dry_run=dry_run)


def _rulesets(conf: OrgConf, ctx: Context, dry_run: bool) -> Result:
    return sync_rulesets(conf, ctx, BODIES, dry_run=dry_run)


def _credentials(conf: OrgConf, ctx: Context, dry_run: bool) -> Result:
    return sync_credentials(conf, ctx, dry_run=dry_run)


def _collaborators(conf: OrgConf, ctx: Context, dry_run: bool) -> Result:
    return sync_collaborators(conf, ctx, dry_run=dry_run)


# The four reconcilers by name, in the order they run.
RECONCILERS: tuple[tuple[str, Reconciler], ...] = (
    ("settings", _settings),
    ("rulesets", _rulesets),
    ("credentials", _credentials),
    ("collaborators", _collaborators),
)


def outcome(name: str, result: Result) -> Outcome:
    """
    Return ``result`` as an outcome: its reported lines and its exit code.

    A run that stopped on a read it cannot do without has no code and one
    ``UNREAD`` line naming the read: a refused read names nobody, and the report
    is not verified.
    Raises RuntimeError for a run that stopped for any other reason.
    """
    if result.code == 2:
        refused = [line for line in result.lines if line.startswith(REFUSED_READ)]
        if not refused:
            msg = f"the {name} reconciler stopped (exit 2): {result.lines[-1]}"
            raise RuntimeError(msg)
        return Outcome(name, None, [f"UNREAD {refused[0].removeprefix('error: ')}"])
    lines = [line for line in result.lines if line.startswith(REPORTED)]
    return Outcome(name, result.code, lines)


def reconcile_repo(
    conf: OrgConf,
    repo: Repo,
    *,
    run: Run,
    private: tuple[str, ...],
    secrets: Path,
    dry_run: bool,
    gate: Gate | None = None,
) -> list[Outcome]:
    """
    Run the four reconcilers on ``conf`` for ``repo`` alone; one outcome each.

    ``private`` names the repositories the org file declares private,
    ``secrets`` the secrets directory secret material is read from;
    ``gate`` keeps out each fix it refuses (None: none).
    Raises what ``outcome`` raises, and what ``run`` raises for a write.
    """
    return [
        outcome(
            name,
            reconciler(
                conf,
                Context(run, private, f"only:{repo.name}", secrets, _bound(gate, name)),
                dry_run,
            ),
        )
        for name, reconciler in RECONCILERS
    ]


def _bound(gate: Gate | None, name: str) -> Callable[[str], bool] | None:
    """``gate`` for the reconciler ``name``'s fixes alone."""
    if gate is None:
        return None
    return lambda fix: gate(name, fix)
