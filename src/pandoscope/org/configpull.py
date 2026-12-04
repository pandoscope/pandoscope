"""
The config pull request ``apply`` runs from (ruling 2 of #75, 2026-11-30).

``apply`` runs from the config pull request's branch, before the merge.
It refuses until every check on that pull request's head is green
(the principal's fourth ruling on #75, comment 7280321585: the merge-approval
check is one of them), and when the branch lacks the default branch's newest commit.
The snapshot is committed onto the same branch, so the pull request merges
with both; a snapshot without a config change goes onto it too while it is
open, and in a pull request of its own once the config has merged.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from pandoscope.org.forge import Run
from pandoscope.org.member import ConfigCommit, Member

# How origin names a repository on the forge: https or ssh, with or without .git.
FORGE_URL = re.compile(
    r"github\.com[:/](?P<slug>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)


# The check of pandoscope/pandoscope#88 that holds a config pull request until
# its snapshot is in: it turns green only after apply, so apply leaves it out.
# DECISION:IFACE — #88's workflow must name its check this way.
SNAPSHOT_GATE = "pandoscope snapshot"
# A check run's conclusions that count as green.
GREEN = ("success", "neutral", "skipped")


@dataclass(frozen=True)
class ConfigPull:
    """
    The branch the config checkout is on, and its open pull request.

    ``repo`` is the config repository as ``<owner>/<name>``;
    ``number``, ``url`` and ``head`` (its newest commit on the forge)
    are None when no pull request is open for ``branch``.
    """

    repo: str
    branch: str
    number: int | None
    url: str | None
    head: str | None = None


def config_repo(meta: Path, git: Run) -> str:
    """
    Return the config repository ``meta`` is a clone of, as ``<owner>/<name>``.

    Raises ValueError when origin names no repository on the forge.
    """
    url = git(["git", "-C", str(meta), "config", "--get", "remote.origin.url"], None)
    found = FORGE_URL.search(url.strip())
    if not found:
        msg = (
            f"{meta}'s origin ({url.strip()}) names no repository on the forge;"
            " status and apply run from a clone of the org's config repository"
        )
        raise ValueError(msg)
    return found["slug"]


def adding(repo: str, path: str, *, run: Run) -> list[ConfigPull]:
    """
    Return each open pull request of ``repo`` that adds the file ``path``.

    Raises what ``run`` raises.
    """
    pages = json.loads(
        run(
            [
                "gh",
                "api",
                "--paginate",
                "--slurp",
                f"repos/{repo}/pulls?state=open&per_page=100",
            ],
            None,
        )
    )
    found = []
    for pull in (pull for page in pages for pull in page):
        files = json.loads(
            run(
                [
                    "gh",
                    "api",
                    "--paginate",
                    "--slurp",
                    f"repos/{repo}/pulls/{pull['number']}/files?per_page=100",
                ],
                None,
            )
        )
        added = [
            item
            for page in files
            for item in page
            if item["filename"] == path and item["status"] == "added"
        ]
        if added:
            found.append(
                ConfigPull(
                    repo,
                    str(pull["head"]["ref"]),
                    int(pull["number"]),
                    str(pull["html_url"]),
                    str(pull["head"]["sha"]),
                )
            )
    return found


def config_pull(
    member: Member, commit: ConfigCommit, *, run: Run, git: Run
) -> ConfigPull:
    """
    Return the config pull request of ``member``'s checkout, refusing a stale branch.

    Raises ValueError when origin names no repository on the forge,
    and when the branch lacks the newest commit of the default branch on the forge.
    """
    meta = member.meta
    repo = config_repo(meta, git)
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
    first = pulls[0]
    return ConfigPull(
        repo,
        branch,
        int(first["number"]),
        str(first["html_url"]),
        str(first["head"]["sha"]),
    )


def unchecked(pull: ConfigPull, sha: str, *, run: Run) -> tuple[str | None, list[str]]:
    """
    Return why ``pull`` does not let apply write, and each check that is not green.

    ``sha`` is the config commit checked out. The reason is None when the pull
    request's head is ``sha`` and every check on it is green.
    Every check run and every status counts, several of one name too:
    a name is green only when each of them is.
    A pending check counts as one that failed; the snapshot gate is left out.
    The checks are named, as ``<name> (<state>)``, only when they are the reason:
    they alone can be overridden (``--force``).
    Raises what ``run`` raises.
    """
    if pull.number is None:
        why = (
            f"no open pull request of {pull.repo} for branch {pull.branch}:"
            " apply writes to live only config whose pull request has every check"
            f" green; push {pull.branch} and open a pull request for it"
        )
        return why, []
    if pull.head != sha:
        why = (
            f"pull request {pull.url} has {pull.head} as its head, not the config"
            f" checked out ({sha}): its checks are another commit's;"
            f" push {pull.branch}, or pull it, then run apply again"
        )
        return why, []
    pages = json.loads(
        run(
            [
                "gh",
                "api",
                "--paginate",
                "--slurp",
                f"repos/{pull.repo}/commits/{sha}/check-runs?per_page=100",
            ],
            None,
        )
    )
    runs = [item for page in pages for item in page["check_runs"]]
    combined = json.loads(
        run(
            [
                "gh",
                "api",
                "--paginate",
                "--slurp",
                f"repos/{pull.repo}/commits/{sha}/status?per_page=100",
            ],
            None,
        )
    )
    statuses = [item for page in combined for item in page["statuses"]]
    # Finding 3 of the mythos review of #86: every run and every status counts,
    # so one of a name never hides another of that name; finding 1 of the
    # second: a status past the first page counts too.
    states = [
        (
            str(item["name"]),
            str(item["conclusion"]) if item["status"] == "completed" else "pending",
        )
        for item in runs
    ]
    states += [(str(item["context"]), str(item["state"])) for item in statuses]
    states = [(name, state) for name, state in states if name != SNAPSHOT_GATE]
    if not states:
        # DECISION:SCOPE — no check at all is no approval: the merge-approval
        # check is one of the checks, so a head without any has none.
        why = (
            f"no check ran on the head of pull request {pull.url}:"
            " apply writes to live only once every check there is green,"
            " the merge-approval check among them"
        )
        return why, []
    red = [f"{name} ({state})" for name, state in sorted(states) if state not in GREEN]
    if not red:
        return None, []
    why = (
        f"not every check on the head of pull request {pull.url} is green:"
        f" {', '.join(red)}; apply writes to live only once they are"
        " (the principal may override this with --force)"
    )
    return why, red
