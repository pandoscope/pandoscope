"""
Run meta's reconcilers: the contract every caller relies on.

Each reconciler is a ``scripts/sync-gh-*.sh`` in a meta checkout.
It reads its conf from a ``SYNC_*_CONF`` env var
and its org from that conf's ``ORG=`` line
(interface authority: each script's header comment).
Exit 0 means converged, 1 means DRIFT or MANUAL lines remain,
anything else is a usage or conf error.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

Exec = Callable[[list[str], dict[str, str]], tuple[int, str]]
REPORTED = ("DRIFT", "MANUAL", "FIXED")
# meta's scripts/lib/scope.sh declares with this top-level line that every
# reconciler narrows its repos to SYNC_REPOS (pandoscope/meta#212),
# and prints a read it was refused as an UNREAD line of its own, not as MANUAL
# (pandoscope/meta#223; finding 5 of the trial of #86).
CONTRACT = "SYNC_REPOS_CONTRACT=2"
CONTRACT_LINE = re.compile(rf"^{CONTRACT}$", re.MULTILINE)


@dataclass(frozen=True)
class Outcome:
    """
    What one reconciler did.

    ``code`` is its exit status, None when it was skipped.
    ``lines`` are its DRIFT, MANUAL and FIXED lines, or the reason it was skipped.
    """

    name: str
    code: int | None
    lines: list[str]


def run_script(cmd: list[str], env: dict[str, str]) -> tuple[int, str]:
    """Run ``cmd`` with ``env`` over the process environment; return code and output."""
    done = subprocess.run(  # noqa: S603 - commands are built here, not from input
        cmd,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr


def require_narrowing(meta: Path) -> None:
    """
    Refuse a meta checkout that does not declare the ``SYNC_REPOS`` contract.

    The contract is the top-level line ``SYNC_REPOS_CONTRACT=2``
    in ``scripts/lib/scope.sh``:
    meta declares with it that every reconciler narrows its repos to ``SYNC_REPOS``
    and prints a refused read as an ``UNREAD`` line.
    Mirrored pair: meta's ``scripts/lib/scope.sh`` is the authority on the line.
    Raises ValueError naming the contract.
    """
    # DECISION:SEC — a reconciler that ignores SYNC_REPOS reconciles the whole org,
    # and the rulesets sync deletes managed rulesets on every repo it reads as
    # out of scope; so a checkout that does not declare the contract is refused
    # before anything runs. A name found in the scripts is no proof (a comment,
    # or a commit of meta#212 whose narrowed runs are not yet correct).
    scope = meta / "scripts" / "lib" / "scope.sh"
    if scope.exists() and CONTRACT_LINE.search(scope.read_text()):
        return
    found = "does not declare it" if scope.exists() else "is missing"
    msg = (
        f"meta checkout {meta} cannot narrow a reconcile with SYNC_REPOS,"
        f" so it would reconcile the whole org: {scope} {found};"
        f" the reconcilers honour SYNC_REPOS, and print a refused read as UNREAD,"
        f" from the meta that declares {CONTRACT} there"
        " (pandoscope/meta#212, pandoscope/meta#223)"
    )
    raise ValueError(msg)
