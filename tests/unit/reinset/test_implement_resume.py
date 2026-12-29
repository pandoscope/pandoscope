"""A composer run again lists the fix order's work as the first run (pandoscope#202)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pandoscope.reinset.compose import Composition, compose

from .conftest import ENV_RUN7_FIRED, SHORTCODES, fire, git, pr_clone
from .test_compose import _bundles

# A fix order on a pull request of the waybill itself:
# the clone that holds the order's branch also holds the pull request's branch.
NAME = "implement_fix_sonnet_wb185_2"
BRANCH = f"order/{NAME}"
SUBJECT = "pandoscope/waybill#185"
PR_BRANCH = "claude/wb184-work"
REVIEW = "review_spec-fidelity_sonnet_wb185_1"
ORDER = (
    f"id: {NAME}\nrole: implementer\npass: fix\nmodel_tier: sonnet\n"
    f"subject: {SUBJECT}\ntickets: []\n"
)
MAP = json.dumps({**SHORTCODES, "wb": "pandoscope/waybill"})
README = {"dispositions/README.md": "# Disposition files\n"}


def disposition(finding: int, status: str = "open") -> str:
    """A disposition file with one entry that the subject owns."""
    return (
        f"entries:\n  - {{finding: {finding}, at: 'a:1', "
        f"owner: [{SUBJECT}], status: '{status}'}}\n"
    )


def review_result(text: str) -> str:
    """The result file of the review, with one finding that says ``text``."""
    finding = {"file": "a.py", "line": 1, "finding": text}
    return json.dumps({"order_id": REVIEW, "findings": [finding]})


def write_and_commit(work: Path, files: dict[str, str], message: str) -> None:
    """Write ``files`` into ``work`` and commit them."""
    for name, text in files.items():
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(work, "add", "-A")
    git(work, "commit", "-q", "--allow-empty", "-m", message)


def fired_fix(
    session_root: Path,
    order_files: dict[str, str],
    pr_files: dict[str, str],
    order: str = ORDER,
) -> None:
    """
    Make a session that a fix order on a waybill pull request fired.

    One waybill clone holds the order's branch and the pull request's branch.
    The clone stands on the order's branch.
    The order's branch holds the file ``order``, the shortcodes and ``order_files``,
    the pull request's branch holds ``pr_files``.
    """
    pr_clone(session_root, "waybill", 185)
    origin = session_root.parent / "waybill-origin.git"
    work = session_root.parent / "waybill-origin-work"
    git(work, "switch", "-q", "-c", PR_BRANCH, "main")
    write_and_commit(work, pr_files, "chore: the pull request's work")
    git(work, "push", "-q", str(origin), PR_BRANCH, f"+{PR_BRANCH}:refs/pull/185/head")
    git(work, "switch", "-q", "-c", BRANCH, "main")
    placed = {"shortcodes.json": MAP, f"orders/{NAME}.yml": order, **order_files}
    write_and_commit(work, placed, f"chore(orders): place {NAME}")
    git(work, "push", "-q", str(origin), BRANCH)
    clone = session_root / "waybill"
    git(clone, "fetch", "-q", "origin")
    git(clone, "switch", "-q", "--detach", f"origin/{BRANCH}")
    _bundles(session_root)


def check_out_the_pull_requests_branch(session_root: Path) -> None:
    """The worker checks out the branch of the pull request it fixes."""
    git(session_root / "waybill", "switch", "-q", PR_BRANCH)


def composed(session_root: Path, home: Path, path_dirs: list[Path]) -> Composition:
    """One composer run of the session that the order fired."""
    env = {**ENV_RUN7_FIRED, **fire(NAME)}
    return compose(env, session_root, home, path_dirs)


def work_lines(composition: Composition) -> list[str]:
    """The lines of the task that list the work: each finding and each entry."""
    return [
        line
        for line in composition.render_text.splitlines()
        if line.startswith(("  - `", "  - finding "))
    ]


# What the pull request's branch holds, by what it says about the entry.
PR_TREES = {
    "a folder without the entry": README,
    "no disposition folder": {},
    "the entry answered": {
        **README,
        "dispositions/review-x.yml": disposition(0, "fixed pandoscope/waybill@abc1234"),
    },
    "an entry more": {
        **README,
        "dispositions/review-x.yml": disposition(0),
        "dispositions/review-y.yml": disposition(7),
    },
}


@pytest.mark.parametrize("pr_files", PR_TREES.values(), ids=list(PR_TREES))
def test_a_resume_lists_the_entries_of_the_first_run_whatever_is_checked_out(
    session_root: Path, home: Path, path_dirs: list[Path], pr_files: dict[str, str]
) -> None:
    entries = {**README, "dispositions/review-x.yml": disposition(0)}
    fired_fix(session_root, entries, pr_files)
    first = composed(session_root, home, path_dirs)
    assert first.role == "implementer", first.errors
    assert work_lines(first) == ["  - `review-x.yml`, finding 0 at `a:1`"]
    check_out_the_pull_requests_branch(session_root)
    resumed = composed(session_root, home, path_dirs)
    assert resumed.errors == []
    assert resumed.role == "implementer"
    assert work_lines(resumed) == work_lines(first)


@pytest.mark.parametrize(
    "pr_files",
    [README, {**README, f"results/{REVIEW}.json": review_result("Another one.")}],
    ids=["no result of the review", "another result under its name"],
)
def test_a_resume_lists_the_findings_of_the_first_run_whatever_is_checked_out(
    session_root: Path, home: Path, path_dirs: list[Path], pr_files: dict[str, str]
) -> None:
    # A chain: the order's branch stacks on the review's branch
    # and carries its result, and origin holds no branch of the review.
    result = {f"results/{REVIEW}.json": review_result("The departure.")}
    order = ORDER + f"answers: {REVIEW}\n"
    fired_fix(session_root, {**README, **result}, pr_files, order)
    first = composed(session_root, home, path_dirs)
    assert first.role == "implementer", first.errors
    assert work_lines(first) == ["  - finding 0: `a.py:1`: The departure."]
    check_out_the_pull_requests_branch(session_root)
    resumed = composed(session_root, home, path_dirs)
    assert resumed.errors == []
    assert resumed.role == "implementer"
    assert work_lines(resumed) == work_lines(first)


def test_a_refused_work_list_names_the_ref_the_composer_read(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    entry = {"dispositions/review-x.yml": disposition(0)}
    fired_fix(session_root, README, {**README, **entry})
    check_out_the_pull_requests_branch(session_root)
    refused = composed(session_root, home, path_dirs)
    assert refused.role is None
    folder = session_root / "waybill" / "dispositions"
    looked = f"{folder} at refs/remotes/origin/{BRANCH} has an entry"
    assert looked in " ".join(refused.errors)


def test_a_result_that_only_the_reviews_branch_holds_is_still_listed(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    fired_fix(session_root, README, README, ORDER + f"answers: {REVIEW}\n")
    work = session_root.parent / "waybill-origin-work"
    git(work, "switch", "-q", "-c", f"order/{REVIEW}", "main")
    result = {f"results/{REVIEW}.json": review_result("The departure.")}
    write_and_commit(work, result, f"result: {REVIEW}")
    origin = session_root.parent / "waybill-origin.git"
    git(work, "push", "-q", str(origin), f"order/{REVIEW}")
    check_out_the_pull_requests_branch(session_root)
    resumed = composed(session_root, home, path_dirs)
    assert resumed.errors == []
    assert work_lines(resumed) == ["  - finding 0: `a.py:1`: The departure."]


def test_a_review_result_found_nowhere_names_the_ref_it_was_looked_for(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    fired_fix(session_root, README, README, ORDER + f"answers: {REVIEW}\n")
    refused = composed(session_root, home, path_dirs)
    result = session_root / "waybill" / "results" / f"{REVIEW}.json"
    looked = f"looked for {result} at refs/remotes/origin/{BRANCH}, and the branch"
    assert looked in " ".join(refused.errors)


def test_an_order_branch_without_the_folder_is_an_error_whatever_the_tree_holds(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    entry = {"dispositions/review-x.yml": disposition(0)}
    fired_fix(session_root, {}, {**README, **entry})
    check_out_the_pull_requests_branch(session_root)
    refused = composed(session_root, home, path_dirs)
    folder = session_root / "waybill" / "dispositions"
    missing = f"{folder} is missing at refs/remotes/origin/{BRANCH}"
    assert missing in " ".join(refused.errors)
