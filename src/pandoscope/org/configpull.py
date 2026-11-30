"""
The config pull request ``apply`` runs from (ruling 2 of #75, 2026-11-30).

``apply`` runs from the config pull request's branch, before the merge.
It refuses until an approver the org file names approved that pull request,
and when the branch lacks the default branch's newest commit.
The snapshot is committed onto the same branch, so the pull request merges
with both; a snapshot without a config change goes in a pull request of its own.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from pandoscope.org import snapshot
from pandoscope.org.forge import Run
from pandoscope.org.member import ConfigCommit, Member

# How origin names a repository on the forge: https or ssh, with or without .git.
FORGE_URL = re.compile(
    r"github\.com[:/](?P<slug>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)


@dataclass(frozen=True)
class ConfigPull:
    """
    The branch the config checkout is on, and its open pull request.

    ``repo`` is the config repository as ``<owner>/<name>``;
    ``number`` and ``url`` are None when no pull request is open for ``branch``.
    """

    repo: str
    branch: str
    number: int | None
    url: str | None


def config_pull(
    member: Member, commit: ConfigCommit, *, run: Run, git: Run
) -> ConfigPull:
    """
    Return the config pull request of ``member``'s checkout, refusing a stale branch.

    Raises ValueError when origin names no repository on the forge,
    and when the branch lacks the newest commit of the default branch on the forge.
    """
    meta = member.meta
    url = git(["git", "-C", str(meta), "config", "--get", "remote.origin.url"], None)
    found = FORGE_URL.search(url.strip())
    if not found:
        msg = (
            f"{meta}'s origin ({url.strip()}) names no repository on the forge;"
            " apply runs from a clone of the org's config repository"
        )
        raise ValueError(msg)
    repo = found["slug"]
    default = commit.default_branch.removeprefix("origin/")
    newest = json.loads(run(["gh", "api", f"repos/{repo}/branches/{default}"], None))
    sha = newest["commit"]["sha"]
    try:
        git(["git", "-C", str(meta), "merge-base", "--is-ancestor", sha, "HEAD"], None)
    except RuntimeError as error:
        msg = (
            f"the branch checked out in {meta} lacks the newest commit of {default}"
            f" on the forge ({sha}): fetch, merge {default} into the branch,"
            " push it, then run apply again"
        )
        raise ValueError(msg) from error
    branch = git(["git", "-C", str(meta), "branch", "--show-current"], None).strip()
    owner = repo.split("/")[0]
    pages = json.loads(
        run(
            [
                "gh",
                "api",
                "--paginate",
                "--slurp",
                f"repos/{repo}/pulls?head={owner}:{branch}&state=open&per_page=100",
            ],
            None,
        )
    )
    pulls = [pull for page in pages for pull in page]
    if not pulls:
        return ConfigPull(repo, branch, None, None)
    return ConfigPull(repo, branch, int(pulls[0]["number"]), str(pulls[0]["html_url"]))


def unapproved(member: Member, pull: ConfigPull, *, run: Run, git: Run) -> str | None:
    """
    Return why ``pull`` does not let apply write; None when it does.

    It lets apply write when an approver the org file names approved it
    in their latest review, of a commit whose config, the snapshots aside,
    is the config checked out.
    """
    approvers = ", ".join(member.approvers)
    if pull.number is None:
        return (
            f"no open pull request of {pull.repo} for branch {pull.branch}:"
            " apply writes to live only config an approver approved;"
            f" open a pull request for {pull.branch} and have an approver"
            f" ({approvers}) approve it"
        )
    pages = json.loads(
        run(
            [
                "gh",
                "api",
                "--paginate",
                "--slurp",
                f"repos/{pull.repo}/pulls/{pull.number}/reviews?per_page=100",
            ],
            None,
        )
    )
    latest: dict[str, dict[str, str]] = {}
    for review in (review for page in pages for review in page):
        login = review["user"]["login"]
        # A comment leaves a reviewer's verdict as it was, as on the forge.
        if login in member.approvers and review["state"] != "COMMENTED":
            latest[login] = review
    approved = [
        review["commit_id"]
        for review in latest.values()
        if review["state"] == "APPROVED"
    ]
    # DECISION:SEC — an approval counts for the config it saw: a commit pushed
    # after it that changes config (anything but the snapshots) needs a new one.
    # The snapshot commits apply itself adds onto the branch keep it.
    if any(_same_config(member.meta, sha, git) for sha in approved):
        return None
    return (
        f"pull request {pull.url} has no approval by an approver ({approvers})"
        " of the config this branch holds: apply writes to live only after"
        " that approval; have an approver approve the pull request as it stands"
    )


def _same_config(meta: Path, sha: str, git: Run) -> bool:
    """Whether commit ``sha`` holds the config checked out, the snapshots aside."""
    try:
        changed = git(
            [
                "git",
                "-C",
                str(meta),
                "diff",
                "--name-only",
                sha,
                "HEAD",
                "--",
                ".",
                f":(exclude){snapshot.SNAPSHOT_DIR}",
            ],
            None,
        )
    except RuntimeError:
        # A reviewed commit this clone lacks cannot be compared: no approval.
        return False
    return not changed.strip()
