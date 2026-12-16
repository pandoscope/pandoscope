"""The commit that a folder's git clone has checked out (pandoscope#172)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CloneHead:
    """The clone at ``root`` has the commit ``commit`` checked out."""

    root: Path
    commit: str


@dataclass(frozen=True)
class NoClone:
    """git found no clone around the folder, and said ``complaint``."""

    complaint: str


@dataclass(frozen=True)
class NoCommit:
    """The clone at ``root`` holds the folder; git named no commit: ``complaint``."""

    root: Path
    complaint: str


def clone_head(folder: Path) -> CloneHead | NoClone | NoCommit:
    """
    Return the clone that holds ``folder`` and the commit it has checked out.

    Returns NoClone, with what git said, when git finds no clone around ``folder``,
    and NoCommit, with the clone and what git said,
    when git finds the clone but names no commit checked out in it.
    Raises FileNotFoundError when git is not on PATH.
    """
    top = _git(folder, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        return NoClone(top.stderr.strip())
    root = Path(top.stdout.strip())
    # git log, not rev-parse --short: on a clone without a commit
    # rev-parse says only "Needed a single revision".
    head = _git(folder, "log", "-1", "--no-show-signature", "--format=%h")
    if head.returncode != 0:
        return NoCommit(root, _first_line(head.stderr))
    return CloneHead(root, head.stdout.strip())


def _git(folder: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run git with ``args`` in ``folder``."""
    return subprocess.run(  # noqa: S603
        ["git", "-C", str(folder), *args],  # noqa: S607
        check=False,
        capture_output=True,
        text=True,
    )


def _first_line(text: str) -> str:
    """The first line of what git said, without the usage hint that follows it."""
    lines = text.strip().splitlines()
    return lines[0] if lines else ""
