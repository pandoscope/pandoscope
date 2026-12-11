"""
A member repository: one whose entry is in an org's config (#77, ruling 10 of #75).

The org's config is its meta checkout: the org file ``org.yml`` at its root
and the reconcilers' confs, used unchanged.
A standalone repository has a config file of its own (``pandoscope.yml``);
it comes with ``/.pando/`` in pandoscope/pandoscope#79, and is refused until then.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

import yaml

from pandoscope.org.forge import Run
from pandoscope.org.plan import Repo
from pandoscope.org.planfile import (
    read_agent,
    read_approvers,
    read_entry,
    read_plan,
)

ORG_FILE = "org.yml"
# The secrets directory of a config checkout: secret material, never committed.
SECRETS_DIR = ".secrets"
# The org's own settings files: meta's reconcilers and their confs.
SETTINGS_DIR = "scripts/"
# What a config commit changes: the org file, or the settings files.
CONFIG_PATHS = (ORG_FILE, SETTINGS_DIR)
STANDALONE_TICKET = "pandoscope/pandoscope#79"


@dataclass(frozen=True)
class Member:
    """
    A member repository and the config it is a member through.

    ``org`` owns it; ``repo`` is its entry; ``agent`` the login the org's
    sessions act as; ``meta`` the config checkout; ``plan`` every entry
    of the org file; ``approvers`` the human logins whose approval of a
    config pull request lets ``apply`` write.
    """

    org: str
    repo: Repo
    agent: str
    meta: Path
    plan: list[Repo]
    approvers: tuple[str, ...] = ()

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


def resolve(target: str, meta: str | None, org_file: Path | None = None) -> Member:
    """
    Return the member repository ``target`` names in the config checkout ``meta``.

    ``target`` is the repository's name.
    ``org_file`` is read in place of ``meta``'s own, for an entry not written yet.
    Raises ValueError for a ``target`` that is a repo-mode file (standalone,
    naming the ticket that brings it) or another file (as ``read_entry``),
    for no ``meta``,
    for a ``meta`` without an org file, an org file without ``target``
    or without an agent, and what ``read_plan`` refuses.
    """
    path = Path(target)
    if path.is_file():
        owner, repo = read_entry(path)
        msg = (
            f"{path} is the config file of {owner}/{repo.name} alone:"
            " a standalone repository."
            f" Standalone repositories come with {STANDALONE_TICKET};"
            " this command manages a member repository of an org's config (--meta)"
        )
        raise ValueError(msg)
    if not meta:
        msg = f"give --meta, the org's config checkout that lists {target!r}"
        raise ValueError(msg)
    checkout = Path(meta)
    org_file = org_file or checkout / ORG_FILE
    if not org_file.exists():
        msg = (
            f"{checkout} has no {ORG_FILE}:"
            f" `pandoscope init repo --meta {checkout}` writes the org's first one"
        )
        raise ValueError(msg)
    data = yaml.safe_load(org_file.read_text())
    org = data.get("org") if isinstance(data, dict) else None
    if not isinstance(org, str):
        msg = f"{org_file} names no org"
        raise ValueError(msg)
    plan = read_plan(org_file, org)
    entries = {repo.name: repo for repo in plan}
    if target not in entries:
        msg = (
            f"{org_file} lists no repository {target!r} (it lists {sorted(entries)}):"
            f" `pandoscope init repo --meta {checkout}` adds its entry"
        )
        raise ValueError(msg)
    agent = read_agent(org_file)
    if agent is None:
        msg = f"{org_file} names no agent; status and apply need agent: <login>"
        raise ValueError(msg)
    approvers = tuple(read_approvers(org_file))
    return Member(org, entries[target], agent, checkout, plan, approvers)


def entry_committed(member: Member, git: Run) -> bool:
    """
    Return whether the commit ``member.meta`` has checked out holds its entry as is.

    False when that commit's org file lacks the entry or holds another one
    than the working tree's.
    Raises what ``git`` raises for anything but an org file the commit lacks.
    """
    try:
        text = git(["git", "-C", str(member.meta), "show", f"HEAD:{ORG_FILE}"], None)
    except RuntimeError as error:
        said = str(error)
        if "does not exist" not in said and "exists on disk, but not in" not in said:
            raise
        return False
    org = member.org
    with tempfile.TemporaryDirectory(prefix="pandoscope-org-") as scratch:
        committed = Path(scratch) / ORG_FILE
        committed.write_text(text)
        try:
            entries = read_plan(committed, org)
        except ValueError:
            return False
    return member.repo in entries


def uncommitted(meta: Path, git: Run) -> list[str]:
    """Return ``git status --porcelain``'s lines for ``meta``: empty when clean."""
    out = git(["git", "-C", str(meta), "status", "--porcelain"], None)
    return [line for line in out.splitlines() if line.strip()]


def config_commit(meta: Path, git: Run) -> ConfigCommit:
    """
    Return the commit ``meta`` has checked out and whether it is on the default branch.

    Raises ValueError when ``meta`` has no ``origin/HEAD``,
    naming the command that sets it, and what ``git`` raises.
    """
    sha = git(["git", "-C", str(meta), "rev-parse", "HEAD"], None).strip()
    try:
        default = git(
            ["git", "-C", str(meta), "rev-parse", "--abbrev-ref", "origin/HEAD"], None
        ).strip()
    except RuntimeError as error:
        msg = (
            f"{meta} has no origin/HEAD, so the default branch of its config"
            f" is not known: run `git remote set-head origin --auto` in {meta}"
        )
        raise ValueError(msg) from error
    try:
        git(["git", "-C", str(meta), "merge-base", "--is-ancestor", sha, default], None)
    except RuntimeError as error:
        # merge-base --is-ancestor answers "no" with exit 1 and nothing on stderr.
        if "exit 1)" not in str(error):
            raise
        return ConfigCommit(sha, default, on_default=False)
    return ConfigCommit(sha, default, on_default=True)


def config_of(meta: Path, rev: str, git: Run) -> str | None:
    """
    Return the config commit of ``rev`` in ``meta``: the newest that changed config.

    That is ``rev`` itself, or the newest commit before it, following first
    parents, that changes a path of ``CONFIG_PATHS``; a merge counts by what
    it changes against its first parent.
    A commit that changes no config, such as a snapshot's, has the config
    commit before it, so the config of two commits is the same exactly when
    their config commits are.
    None when no commit up to ``rev`` changed config.
    Raises what ``git`` raises, for a ``rev`` that names no commit too.
    """
    found = git(
        [
            "git",
            "-C",
            str(meta),
            "log",
            "--first-parent",
            "-1",
            "--format=%H",
            rev,
            "--",
            *CONFIG_PATHS,
        ],
        None,
    ).strip()
    return found or None
