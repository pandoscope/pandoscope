"""
A directory only the current user can change, reached and used through file descriptors.

`walk` opens a directory one component at a time from ``/``, never following
a symlink but a root-owned one in a directory only root can change, and checks
every directory on the way. `check_private`, `lock`, `full_sync` and
`read_small` work on the descriptor it returns, so nothing is looked up by
path again once the directory is checked.
"""

from __future__ import annotations

from pathlib import Path


def walk(path: Path, *, create: bool) -> int:
    """
    Open the directory ``path`` and return its descriptor; the caller closes it.

    Every directory above it must belong to the user or root and be
    writable by no one else unless sticky. With ``create``, missing
    directories are made with mode 0700; without, a missing one raises
    FileNotFoundError.
    Raises ValueError for a ``..`` in ``path``, a symlink that is not
    root's own in a root-only directory, a symlink or non-directory as the
    last component, or a directory above that fails its check.
    """
    raise NotImplementedError


def check_private(fd: int, path: Path) -> None:
    """
    Make sure the open directory ``fd`` (at ``path``) is the user's own.

    It must be writable by no one else.
    Raises ValueError naming what fails: whoever can write it can swap
    the files placed in it.
    """
    raise NotImplementedError


def lock(fd: int, path: Path, wait: float) -> None:
    """
    Take an exclusive lock on the open directory ``fd``, waiting up to ``wait`` seconds.

    Raises ValueError when another run still holds it then.
    """
    raise NotImplementedError


def full_sync(fd: int) -> None:
    """Flush ``fd`` to the drive itself: on macOS, fsync stops at the drive's cache."""
    raise NotImplementedError


def read_small(directory: int, name: str, limit: int, what: str) -> bytes | None:
    """
    Return the content of ``name`` in the open ``directory``.

    None when it is missing.
    Raises ValueError, naming ``what``, when it is a symlink, not a regular
    file, someone else's, or larger than ``limit`` bytes.
    """
    raise NotImplementedError
