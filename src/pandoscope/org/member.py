"""
A member repository: one whose entry is in an org's config (#77, ruling 10 of #75).

The org's config is its meta checkout: the org file ``org.yml`` at its root
and the reconcilers' confs, used unchanged.
A standalone repository has a config file of its own (``pandoscope.yml``);
it comes with ``/.pando/`` in pandoscope/pandoscope#79, and is refused until then.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pandoscope.org.forge import Run
from pandoscope.org.plan import Repo

ORG_FILE = "org.yml"
STANDALONE_TICKET = "pandoscope/pandoscope#79"


@dataclass(frozen=True)
class Member:
    """
    A member repository and the config it is a member through.

    ``org`` owns it; ``repo`` is its entry; ``agent`` the login the org's
    sessions act as; ``meta`` the config checkout; ``plan`` every entry
    of the org file.
    """

    org: str
    repo: Repo
    agent: str
    meta: Path
    plan: list[Repo]

    @property
    def full(self) -> str:
        """Return ``<org>/<name>``."""
        return f"{self.org}/{self.repo.name}"


@dataclass(frozen=True)
class ConfigCommit:
    """
    The commit of the config checkout a command reads.

    ``sha`` is its full hash; ``default_branch`` the remote's default branch
    as git names it (``origin/main``);
    ``on_default`` whether ``sha`` is on that branch.
    """

    sha: str
    default_branch: str
    on_default: bool


def resolve(target: str, meta: str | None) -> Member:
    """
    Return the member repository ``target`` names in the config checkout ``meta``.

    ``target`` is the repository's name.
    Raises ValueError for a ``target`` that is a repo-mode file (standalone,
    naming the ticket that brings it), for no ``meta``,
    for a ``meta`` without an org file, an org file without ``target``
    or without an agent, and what ``read_plan`` refuses.
    """
    raise NotImplementedError


def uncommitted(meta: Path, git: Run) -> list[str]:
    """Return ``git status --porcelain``'s lines for ``meta``: empty when clean."""
    raise NotImplementedError


def config_commit(meta: Path, git: Run) -> ConfigCommit:
    """
    Return the commit ``meta`` has checked out and whether it is on the default branch.

    Raises ValueError when ``meta`` has no ``origin/HEAD``,
    naming the command that sets it, and what ``git`` raises.
    """
    raise NotImplementedError
