"""
What one reconciler run covers: the scope grammar, the org's listing, narrowing.

Every declaration has a scope, and a run can be narrowed to some repositories:

- ``all``: every repository of the org;
- ``only:r1,r2``: exactly these;
- ``except:r1,r2``: every repository but these.

A narrowed run touches nothing outside its repositories, org-level state
included, with one exception: the credentials reconciler adds an admitted
repository to its managed app's installation, an org-level object.

The org's repo listing leaves out, without an error, a private repository the
token cannot see; a reconciler would then check fewer repositories than the org
holds and read as converged. ``private_check`` says so, as UNREAD: once for all of
them when gh's token names its scopes and ``repo`` is not among them, else once
for each repository ``org.yml`` declares private that the listing lacks.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pandoscope.org import forge, syncgh
from pandoscope.org.forge import Run
from pandoscope.org.member import ORG_FILE
from pandoscope.org.syncreport import Report, Stop

GRAMMAR = "use all, only:r1,r2 or except:r1,r2"


@dataclass(frozen=True)
class Context:
    """
    What a run reads and writes with, and what it covers.

    ``private`` names the repositories ``org.yml`` declares private;
    ``narrowed`` the run's scope; ``secrets`` the secrets directory the
    credentials reconciler reads material from (None: it holds none);
    ``gate`` whether a fix is in the part of the plan the owner chose
    (``syncreport.Report.gate``; None: every fix is).
    """

    run: Run
    private: tuple[str, ...] = ()
    narrowed: str = "all"
    secrets: Path | None = None
    gate: Callable[[str], bool] | None = None


@dataclass(frozen=True)
class Listed:
    """One repository of the org's listing: its name, visibility and id."""

    name: str
    visibility: str
    id: int

    @property
    def private(self) -> bool:
        """Whether the listing names it private."""
        return self.visibility == "private"


def kind(scope: str) -> str:
    """Return the word before the colon: all, only or except."""
    return scope.split(":", 1)[0]


def listed(scope: str) -> list[str]:
    """Return the repositories ``scope`` lists; none for ``all``."""
    if ":" not in scope:
        return []
    return [name for name in scope.split(":", 1)[1].split(",") if name]


def lists(scope: str, repo: str) -> bool:
    """Whether ``scope`` lists ``repo``: ``except:a`` lists ``a``, admits the rest."""
    return repo in listed(scope)


def admits(scope: str, repo: str) -> bool:
    """Whether ``scope``, one of the grammar, admits ``repo``."""
    if kind(scope) == "only":
        return lists(scope, repo)
    if kind(scope) == "except":
        return not lists(scope, repo)
    return True


def check_narrowing(scope: str) -> None:
    """
    Refuse a narrowing outside the grammar, or one that lists no repository.

    Either would narrow the run to nothing and report it converged.
    Raises Stop naming the scope and the grammar.
    """
    if scope != "all" and kind(scope) not in ("only", "except"):
        msg = f"SYNC_REPOS='{scope}' is not a scope; {GRAMMAR}"
        raise Stop(msg)
    if scope != "all" and not listed(scope):
        msg = f"SYNC_REPOS='{scope}' names no repo; {GRAMMAR}"
        raise Stop(msg)


def refused(path: str, what: str) -> Stop:
    """Return the stop of a run on a read it cannot do without."""
    return Stop(
        f"error: cannot read {path} ({what}) with this token; nothing was checked"
    )


def listing(run: Run, org: str) -> list[Listed]:
    """
    Return the org's repositories, archived ones left out.

    Raises Stop when the forge refuses the listing.
    """
    path = f"orgs/{org}/repos"
    answer = syncgh.try_read(run, path)
    if answer.reason is not None:
        raise refused(path, "the org's repo listing")
    repos = []
    for item in answer.data:
        if item.get("archived"):
            continue
        visibility = item.get("visibility")
        if visibility is None:
            visibility = "private" if item.get("private") else "public"
        repos.append(Listed(item["name"], visibility, item.get("id", 0)))
    return repos


def private_check(
    report: Report, ctx: Context, org: str, repos: list[Listed]
) -> list[str]:
    """
    Report as UNREAD the private repositories the listing ``repos`` did not reach.

    Judges only the repositories the run's scope admits. Returns those it reported.
    """
    declared = [name for name in ctx.private if admits(ctx.narrowed, name)]
    scopes = _scopes(ctx.run)
    if scopes is not None and "repo" not in scopes:
        # A narrowed run that holds no declared private repository
        # misses nothing for want of the scope.
        if ctx.narrowed != "all" and not declared:
            return []
        held = ", ".join(scopes) or "none"
        report.unreadable(
            f"the private repositories (orgs/{org}/repos): gh's token lacks the repo"
            f" scope (it holds: {held}), so the listing shows none of them."
            " Refresh it: gh auth refresh -s repo"
        )
        return declared
    names = {repo.name for repo in repos}
    missed = [name for name in declared if name not in names]
    for name in missed:
        report.unreadable(
            f"{name} (orgs/{org}/repos): {ORG_FILE} declares it private, and the org's"
            " repo listing lacks it. gh's token may not see it, or it is archived"
            " or not created yet"
        )
    return missed


def narrow(
    report: Report, repos: list[Listed], scope: str, unread: list[str]
) -> list[Listed]:
    """
    Return the repositories of ``repos`` that ``scope`` admits.

    Each repository an ``only:`` scope names that the listing lacks is MANUAL:
    a typo, the wrong case or a repository created seconds ago would otherwise
    leave nothing to check. Names match exactly; a match in another case is
    named, never taken. One ``private_check`` reported (``unread``) gets no line.
    """
    names = [repo.name for repo in repos]
    kept = [repo for repo in repos if admits(scope, repo.name)]
    if kind(scope) != "only":
        return kept
    for named in listed(scope):
        if named in names or named in unread:
            continue
        other = next((name for name in names if name.lower() == named.lower()), None)
        hint = f" (the listing has '{other}'; names match exactly)" if other else ""
        report.manual(
            f"{named}: named by SYNC_REPOS but not in the org's repo listing"
            " (archived repos are left out), so nothing was checked for it."
            f" Check the name{hint}, or rerun if the repo was just created"
        )
    return kept


def covered(
    report: Report, ctx: Context, org: str
) -> tuple[list[Listed], list[Listed]]:
    """
    Return the org's listing and the repositories the run covers, in that order.

    Checks the narrowing, reads the listing, reports the private repositories it
    did not reach and the named repositories it lacks.
    Raises Stop for a refused narrowing or listing.
    """
    check_narrowing(ctx.narrowed)
    repos = listing(ctx.run, org)
    unread = private_check(report, ctx, org, repos)
    return repos, narrow(report, repos, ctx.narrowed, unread)


def _scopes(run: Run) -> list[str] | None:
    """The scopes gh's token names; None when they cannot be read or it names none."""
    try:
        return forge.token_scopes(run)
    except forge.CommandNotFound:
        raise
    except RuntimeError:
        return None
