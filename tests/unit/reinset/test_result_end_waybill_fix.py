"""The end of a fix on a waybill pull request: whatever the clone stands on (#219)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from pandoscope.reinset.result import validate_result
from pandoscope.reinset.result_end import end_result

from .conftest import SHORTCODES, commit, git
from .result_end_support import (
    FINDING,
    WORKER,
    env_of,
    on_origin,
    origin_of,
    start_record,
    waybill,
)

REVIEW = "review_spec-fidelity_opus_wb7_2"
FIX = "implement_fix_opus_wb7_3"
FIX_ORDER = (
    f"id: {FIX}\nrole: implementer\npass: fix\nmodel_tier: opus\n"
    "subject: pandoscope/waybill#7\ntickets: [pandoscope/aet#261]\n"
    f"answers: {REVIEW}\n"
)
PULL_BRANCH = "claude/wb7-change"
MAP = {**SHORTCODES, "wb": "pandoscope/waybill"}
REVIEW_RESULT = {
    **start_record(REVIEW, "reviewer"),
    "findings": [FINDING, FINDING],
}


def waybill_fix(session_root: Path, *, result_on_order_branch: bool = True) -> str:
    """
    A session that a fix order on the waybill's pull request 7 fired.

    The order's branch holds the review's result,
    unless ``result_on_order_branch`` is False.
    Returns the head of pull request 7.
    """
    clone = waybill(
        session_root,
        FIX,
        FIX_ORDER,
        review=REVIEW_RESULT if result_on_order_branch else None,
        review_id=REVIEW,
        shortcodes=MAP,
        entry=False,
    )
    work = session_root.parent / "waybill-work"
    git(work, "switch", "-q", "-c", PULL_BRANCH, "main")
    head = commit(work, "change")
    git(work, "push", "-q", str(origin_of(session_root)), f"HEAD:{PULL_BRANCH}")
    git(work, "push", "-q", str(origin_of(session_root)), "HEAD:refs/pull/7/head")
    # The clone names its forge repository, as a session clone does;
    # git fetches from and pushes to the local origin in its place.
    forge = "https://github.com/pandoscope/waybill"
    git(clone, "remote", "set-url", "origin", forge)
    git(clone, "config", f"url.{origin_of(session_root)}.insteadOf", forge)
    git(clone, "fetch", "-q", "origin")
    return head


def check_out_order_branch(clone: Path) -> None:
    """The clone stays on the order's branch, as the trigger left it."""


def check_out_pull_request(clone: Path) -> None:
    git(clone, "switch", "-q", PULL_BRANCH)


def check_out_default_branch(clone: Path) -> None:
    git(clone, "switch", "-q", "main")


def check_out_without_dispositions(clone: Path) -> None:
    check_out_pull_request(clone)
    git(clone, "rm", "-q", "-r", "dispositions")
    git(clone, "commit", "-q", "-m", "chore: no dispositions")


def check_out_broken_dispositions(clone: Path) -> None:
    check_out_pull_request(clone)
    (clone / "dispositions" / "review-x.yml").write_text("order: review-x\n")


def check_out_another_review_result(clone: Path) -> None:
    check_out_pull_request(clone)
    (clone / "results").mkdir(exist_ok=True)
    other = {**REVIEW_RESULT, "findings": [FINDING, FINDING, FINDING]}
    (clone / "results" / f"{REVIEW}.json").write_text(json.dumps(other))


def write_result(session_root: Path, head: str) -> None:
    """
    The worker writes its result file into the clone's tree.

    It addresses the first finding with ``head`` and declines the second.
    """
    results = session_root / "waybill" / "results"
    results.mkdir(exist_ok=True)
    dispositions = [
        {"finding": 0, "disposition": "addressed", "commit": head},
        {"finding": 1, "disposition": "declined", "reason": "No test can fail."},
    ]
    result = {**start_record(FIX), **WORKER, "dispositions": dispositions}
    (results / f"{FIX}.json").write_text(json.dumps(result, indent=2) + "\n")


def assert_complete(session_root: Path, head: str) -> None:
    """End the result; it is complete, and the clone's branch is untouched."""
    clone = session_root / "waybill"
    before = git(clone, "branch", "--show-current")
    ended = end_result(session_root, env_of(FIX))
    assert ended is not None
    assert ended.problems == []
    result = on_origin(session_root, FIX)
    assert result["state"] == "complete"
    assert result["head"] == head
    assert validate_result(result) == []
    assert git(clone, "branch", "--show-current") == before


def reads_the_tree(check_out: Callable[[Path], None]) -> object:
    """The case of ``check_out``, which fails while the end reads the clone's tree."""
    return pytest.param(check_out, marks=pytest.mark.xfail(strict=True))


@pytest.mark.parametrize(
    "check_out",
    [
        check_out_order_branch,
        reads_the_tree(check_out_pull_request),
        reads_the_tree(check_out_default_branch),
        reads_the_tree(check_out_without_dispositions),
        reads_the_tree(check_out_broken_dispositions),
        reads_the_tree(check_out_another_review_result),
    ],
)
def test_a_fix_of_a_waybill_pull_request_ends_complete_whatever_is_checked_out(
    session_root: Path, check_out: Callable[[Path], None]
) -> None:
    head = waybill_fix(session_root)
    check_out(session_root / "waybill")
    write_result(session_root, head)
    assert_complete(session_root, head)


@pytest.mark.xfail(strict=True)
def test_a_review_result_the_order_branch_lacks_comes_from_the_reviews_branch(
    session_root: Path,
) -> None:
    head = waybill_fix(session_root, result_on_order_branch=False)
    work = session_root.parent / "waybill-work"
    git(work, "switch", "-q", "-c", f"order/{REVIEW}", "main")
    (work / "results").mkdir(exist_ok=True)
    (work / "results" / f"{REVIEW}.json").write_text(json.dumps(REVIEW_RESULT))
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", f"result: {REVIEW}")
    git(work, "push", "-q", str(origin_of(session_root)), f"order/{REVIEW}")
    check_out_another_review_result(session_root / "waybill")
    write_result(session_root, head)
    assert_complete(session_root, head)
