"""
The config pull request ``apply`` runs from (ruling 2 of #75, 2026-11-30).

``apply`` runs from the config pull request's branch, before the merge.
It refuses until every check on that pull request's head is green and every
check suite there has completed, and when the branch lacks the default branch's
newest commit. Three checks are left out, since each turns green only after
``apply`` (rulings 9 and 10 of #96, #113): the snapshot gate, the merge approval
and the aggregate ``ci-ok`` that fails while either is red. Approve last: the
owner's approval at the terminal inside ``apply`` is the go for live, the pull
request's approval of the head that holds the snapshot the go for the merge.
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
# Ruling 10 of #96 (#113), approve last: the template's job that holds a pull
# request until an approver approves its head. It replaces the principal's fourth
# ruling on #75 (comment 7280321585), which counted it among the checks.
# DECISION:IFACE — the template's ci-ok.yml names this job so.
MERGE_APPROVAL = "merge approval"
# Ruling 9 of #96 (#113): the template's aggregate, red while the snapshot gate
# or the merge approval is. What it waited for, workflows that have not started,
# apply reads from the head's check suites instead.
# DECISION:IFACE — the template's ci-ok.yml names its aggregate job so.
AGGREGATE = "ci-ok"
# The checks apply leaves out: each turns green only after apply.
# The app whose check suites apply waits for (``_running``).
ACTIONS_APP = "github-actions"
LEFT_OUT = (SNAPSHOT_GATE, MERGE_APPROVAL, AGGREGATE)
# A check run's conclusions that count as green.
GREEN = ("success", "neutral", "skipped")


@dataclass(frozen=True)
class ConfigPull:
    """
    The branch the config checkout is on, and its open pull request.

    ``repo`` is the config repository as ``<owner>/<name>``;
    ``number``, ``url`` and ``head`` (its newest commit on the forge)
    are None when no pull request is open for ``branch``.
    ``default`` is the default branch's name and ``newest`` its newest commit
    on the forge, when read.
    """

    repo: str
    branch: str
    number: int | None
    url: str | None
    head: str | None = None
    default: str | None = None
    newest: str | None = None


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
        return ConfigPull(repo, branch, None, None, None, default, sha)
    first = pulls[0]
    return ConfigPull(
        repo,
        branch,
        int(first["number"]),
        str(first["html_url"]),
        str(first["head"]["sha"]),
        default,
        sha,
    )


def unchecked(
    pull: ConfigPull, sha: str, *, run: Run, override: bool = True
) -> tuple[str | None, list[str]]:
    """
    Return why ``pull`` does not let apply write, and each check that holds it.

    ``sha`` is the config commit checked out. The reason is None when the pull
    request's head is ``sha``, every check on it is green and every check suite
    on it has completed.
    Every check counts, several of one name too: a name is green only when
    each check of that name is. A check that ran again on the head counts by its
    newest run, a rerun replacing the run before it (``_newest``); a status by
    its newest, as the forge's combined status gives it.
    A pending check counts as one that failed; the checks of ``LEFT_OUT`` are
    left out. A head with no other check is refused: nothing has tested it.
    The checks are named, as ``<name> (<state>)``, and the suites, as
    ``suite <id> of <app> (<status>)``, only when they are the reason:
    they alone can be overridden (``apply repo --force``). ``override`` False
    leaves the override out of the reason: ``apply org`` has none (ruling 10
    of #96).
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
    states = _states(pull.repo, sha, run)
    running = _running(pull.repo, sha, run)
    if not states:
        # DECISION:SCOPE — the intent of "no check at all is no approval" (#77)
        # outlives ruling 10 of #96: approval is no longer read from a check,
        # but a head that no counted check ran on has not been tested at all.
        # No override: --force passes red checks, never missing ones.
        then = (
            f"wait for {', '.join(running)}, then run apply again"
            if running
            else "see that the pull request's workflows run on its head"
        )
        why = (
            f"no check ran on the head of pull request {pull.url}"
            f" but those apply leaves out ({', '.join(LEFT_OUT)}):"
            f" apply writes to live only config that its checks have tested; {then}"
        )
        return why, []
    red = [f"{name} ({state})" for name, state in sorted(states) if state not in GREEN]
    reasons = []
    if red:
        reasons.append(
            f"not every check on the head of pull request {pull.url} is green:"
            f" {', '.join(red)}"
        )
    if running:
        reasons.append(
            f"not every check suite on the head of pull request {pull.url}"
            f" has completed: {', '.join(running)}"
        )
    if not reasons:
        return None, []
    why = f"{'; '.join(reasons)}; apply writes to live only once they are"
    if override:
        why += " (the principal may override this with --force)"
    return why, red + running


def _pages(path: str, key: str, run: Run) -> list[dict[str, object]]:
    """Return every item under ``key`` of each page the forge answers ``path`` with."""
    pages = json.loads(run(["gh", "api", "--paginate", "--slurp", path], None))
    return [item for page in pages for item in page[key]]


def _states(repo: str, sha: str, run: Run) -> list[tuple[str, str]]:
    """
    Return each check run and status on ``sha`` as ``(name, state)``, but ``LEFT_OUT``.

    A run that has not completed is ``pending``.
    """
    runs = _pages(
        f"repos/{repo}/commits/{sha}/check-runs?per_page=100", "check_runs", run
    )
    # Finding 3 of the mythos review of #86: every check and every status
    # counts, so one of a name never hides another of that name; only a
    # check's own earlier run is replaced (``_newest``, the second real run of
    # #96: a check rerun after an edit stayed red). Finding 1 of the second
    # review: a status past the first page counts too.
    # The combined status holds the newest status of each context only.
    statuses = _pages(
        f"repos/{repo}/commits/{sha}/status?per_page=100", "statuses", run
    )
    states = [
        (
            str(item["name"]),
            str(item["conclusion"]) if item["status"] == "completed" else "pending",
        )
        for item in _newest(repo, sha, runs, run)
    ]
    states += [(str(item["context"]), str(item["state"])) for item in statuses]
    return [(name, state) for name, state in states if name not in LEFT_OUT]


def _newest(
    repo: str, sha: str, runs: list[dict[str, object]], run: Run
) -> list[dict[str, object]]:
    """
    Return the newest run of each check on ``sha``, in the order the forge lists them.

    A check is a name of one app, and for GitHub Actions of one workflow on one
    event: the workflow's path and the event of the workflow run whose check
    suite holds the run (``repos/<repo>/actions/runs?head_sha=``). A workflow
    that ran again on the head, after an edit of the pull request or by a
    rerun, opens a new suite or a new attempt, and its runs replace the
    earlier ones; two workflows, two events or two apps that name a check
    alike are two checks, and each counts (finding 3 of the mythos review of
    #86). The newest is the run with the highest id, which the forge assigns
    in the order it creates runs. A run without an id, or of an Actions suite
    no workflow run names, is a check of its own.
    The workflow runs are read only when two runs share a name.
    """
    names = [item.get("name") for item in runs]
    if len(set(names)) == len(names):
        return runs
    workflows = {
        workflow.get("check_suite_id"): (workflow.get("path"), workflow.get("event"))
        for workflow in _pages(
            f"repos/{repo}/actions/runs?head_sha={sha}&per_page=100",
            "workflow_runs",
            run,
        )
    }
    newest: dict[object, dict[str, object]] = {}
    for index, item in enumerate(runs):
        key = _check_of(item, workflows, index)
        held = newest.get(key)
        if held is None or _id(item) > _id(held):
            newest[key] = item
    kept = {id(item) for item in newest.values()}
    return [item for item in runs if id(item) in kept]


def _check_of(
    item: dict[str, object], workflows: dict[object, tuple[object, object]], index: int
) -> tuple[object, ...]:
    """Return what tells the check of the run ``item`` from others of its name."""
    if not isinstance(item.get("id"), int):
        return ("run", index)
    app = item.get("app")
    slug = app.get("slug") if isinstance(app, dict) else None
    suite = item.get("check_suite")
    suite_id = suite.get("id") if isinstance(suite, dict) else None
    if slug != ACTIONS_APP:
        return (slug, item.get("name"))
    if suite_id not in workflows:
        return (slug, "suite", suite_id, item.get("name"))
    return (slug, *workflows[suite_id], item.get("name"))


def _id(item: dict[str, object]) -> int:
    found = item.get("id")
    return found if isinstance(found, int) else -1


def _running(repo: str, sha: str, run: Run) -> list[str]:
    """
    Return each check suite on ``sha`` that has not completed, as ``apply`` names it.

    Ruling 9 of #96: this is what the aggregate ``ci-ok`` waited for, a workflow
    queued or still running, whatever its checks are named.
    Only GitHub Actions' suites count: the forge opens a suite on every push for
    each installed app with checks access, and an app that never runs a check
    leaves its suite queued for good (seen on pandoscope/meta: the Claude app's
    and the runner provider's, each with no check run). Another app's check runs
    still count one by one (``_states``).
    """
    suites = _pages(
        f"repos/{repo}/commits/{sha}/check-suites?per_page=100", "check_suites", run
    )
    running = []
    for suite in suites:
        if suite["status"] == "completed":
            continue
        app = suite.get("app")
        if not isinstance(app, dict) or app.get("slug") != ACTIONS_APP:
            continue
        running.append(f"suite {suite['id']} of {app.get('name')} ({suite['status']})")
    return running
