"""The waybill's files as origin's order branch holds them (pandoscope#128)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


class OrderRefError(Exception):
    """git cannot supply what a ref of the waybill clone holds."""


@dataclass(frozen=True)
class FileAtRef:
    """
    The file at ``path`` of a clone, as the ref ``ref`` holds it.

    It reads and prints as a Path does, for the code that takes either.
    """

    path: Path
    ref: str
    text: str

    def read_text(self) -> str:
        """Return the file's text at ``ref``."""
        return self.text

    def __str__(self) -> str:
        """Return the file and the ref, as an error message names them."""
        return f"{self.path} at {self.ref}"


def tracking_ref(branch: str) -> str:
    """Return the ref under which a clone tracks origin's ``branch``."""
    return f"refs/remotes/origin/{branch}"


def fetch_untracked(clone: Path, branch: str) -> None:
    """
    Fetch origin's ``branch`` into its tracking ref, unless the clone has that ref.

    A tracked branch stays as it is, and origin is not asked.
    Raises OrderRefError, with git's own message,
    when ``clone`` is no clone and when git cannot fetch the branch.
    """
    ref = tracking_ref(branch)
    if _run(clone, "rev-parse", "--verify", "--quiet", ref).returncode != 0:
        # git fetch hands on what the server says, in any encoding.
        # It is only quoted in an error, so a byte that is not UTF-8 is replaced.
        refspec = f"+refs/heads/{branch}:{ref}"
        _git(clone, "fetch", "-q", "origin", refspec, errors="replace")


def read_at(clone: Path, ref: str, rel: str) -> str:
    """
    Return the text of ``rel`` as ``ref`` holds it, whatever the clone's tree holds.

    Raises OrderRefError, with git's own message,
    when ``clone`` is no clone, when it lacks ``ref``
    and when ``ref`` holds no ``rel``.
    """
    return _git(clone, "show", f"{ref}:{rel}")


def files_at(clone: Path, ref: str) -> list[str]:
    """
    Return the path of every file that ``ref`` holds, relative to ``clone``.

    Raises OrderRefError when ``clone`` is no clone and when it lacks ``ref``.
    """
    return _git(clone, "ls-tree", "-r", "-z", "--name-only", ref).split("\0")[:-1]


def _git(clone: Path, *args: str, errors: str = "strict") -> str:
    """
    Run git in ``clone``; raise OrderRefError with git's message on failure.

    ``errors`` names what becomes of output that does not decode, as in ``_run``.
    """
    run = _run(clone, *args, errors=errors)
    if run.returncode != 0:
        msg = f"git {' '.join(args)} in {clone}: {run.stderr.strip()}"
        raise OrderRefError(msg)
    return run.stdout


def _run(
    clone: Path, *args: str, errors: str = "strict"
) -> subprocess.CompletedProcess[str]:
    """
    Run git in ``clone``; raise OrderRefError when ``clone`` is no clone.

    Output that does not decode raises UnicodeDecodeError,
    unless ``errors`` names another handling, as for ``bytes.decode``.
    """
    # In a folder that is no clone, git would read the repository around it.
    if not (clone / ".git").exists():
        msg = f"no clone at {clone}"
        raise OrderRefError(msg)
    return subprocess.run(  # noqa: S603
        ["git", "-C", str(clone), *args],  # noqa: S607
        check=False,
        capture_output=True,
        text=True,
        errors=errors,
    )
