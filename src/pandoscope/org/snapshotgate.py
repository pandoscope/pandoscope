"""
``status snapshot``: a config pull request's check that its snapshots are in (#88).

An org's config repository runs it on each pull request, under the check name
``configpull.SNAPSHOT_GATE``.
For every member repository whose entry in the org file the pull request
adds or changes, the pull request has to carry the snapshot that a finished
``apply`` took of its newest config commit.
It reads git only: no forge call and no credential.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from pandoscope.org.forge import Run
from pandoscope.org.records import Record


@dataclass(frozen=True)
class GateReport:
    """The check's first line, its records and its exit code (``records``)."""

    head: str
    records: list[Record]
    code: int


def default_base(environ: Mapping[str, str]) -> str:
    """
    Return the ref the pull request's range starts from, when ``--base`` is not given.

    ``origin/$GITHUB_BASE_REF`` in a GitHub Actions ``pull_request`` run,
    which sets that variable to the pull request's base branch;
    else ``origin/HEAD``, the config repository's default branch.
    """
    raise NotImplementedError


def snapshot_gate(meta: Path, base: str, *, git: Run) -> GateReport:
    """
    Check the pull request from ``base`` to the commit ``meta`` has checked out.

    Its range starts at the merge base of ``base`` and that commit.
    Returns the report: exit 0 when every added or changed entry has its snapshot,
    1 naming each entry whose snapshot is missing, older than its config
    or not from a finished ``apply``.
    Raises ValueError for refused input: a ``base`` git does not know,
    or an org file that does not hold a valid plan.
    """
    raise NotImplementedError
