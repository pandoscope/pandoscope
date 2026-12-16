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


def clone_head(folder: Path) -> CloneHead | NoClone:
    """
    Return the clone that holds ``folder`` and the commit it has checked out.

    Returns NoClone, with what git said, when git finds no clone around ``folder``.
    Raises FileNotFoundError when git is not on PATH.
    """
    looked = subprocess.run(  # noqa: S603
        ["git", "-C", str(folder), "rev-parse", "--show-toplevel", "--short", "HEAD"],  # noqa: S607
        check=False,
        capture_output=True,
        text=True,
    )
    if looked.returncode != 0:
        return NoClone(looked.stderr.strip())
    root, commit = looked.stdout.split("\n", 1)
    return CloneHead(Path(root), commit.strip())
