"""The end of an implementer's result on a fix: per finding, its answer (#168)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pandoscope.reinset.result import validate_result
from pandoscope.reinset.result_end import end_result

from .conftest import git, pr_clone
from .result_end_support import (
    ENTRIES_FIX,
    FIX,
    FIX_ORDER,
    OPEN_ENTRY,
    REVIEW,
    WORKER,
    entries_fix,
    env_of,
    make_fix,
    on_origin,
    origin_of,
    set_status_on_main,
    start_record,
    waybill,
    write_worker,
)


@pytest.fixture
def fix(session_root: Path) -> str:
    return make_fix(session_root)


# --- the fix pass ------------------------------------------------------------


def test_a_fix_names_each_finding_with_its_commit_or_reason_and_ends_complete(
    session_root: Path, fix: str
) -> None:
    dispositions = [
        {"finding": 0, "disposition": "addressed", "commit": fix},
        {"finding": 1, "disposition": "declined", "reason": "No test can fail."},
    ]
    write_worker(session_root, FIX, **WORKER, dispositions=dispositions)
    ended = end_result(session_root, env_of(FIX))
    assert ended is not None
    assert ended.problems == []
    result = on_origin(session_root, FIX)
    assert result["state"] == "complete"
    assert result["dispositions"] == dispositions
    assert result["pr"] == "pandoscope/aet#262"
    assert result["head"] == fix
    assert result["pass"] == "fix"  # noqa: S105 — the pass, no password
    assert validate_result(result) == []


def test_a_fix_with_a_finding_left_unanswered_ends_failed_naming_it(
    session_root: Path, fix: str
) -> None:
    dispositions = [{"finding": 0, "disposition": "addressed", "commit": fix}]
    write_worker(session_root, FIX, **WORKER, dispositions=dispositions)
    end_result(session_root, env_of(FIX))
    result = on_origin(session_root, FIX)
    assert result["state"] == "failed"
    assert f"finding 1 of the review {REVIEW}" in result["error"]
    assert result["dispositions"] == dispositions


def test_a_fix_that_answers_a_finding_the_review_lacks_ends_failed(
    session_root: Path, fix: str
) -> None:
    dispositions = [
        {"finding": 0, "disposition": "addressed", "commit": fix},
        {"finding": 1, "disposition": "declined", "reason": "No."},
        {"finding": 2, "disposition": "declined", "reason": "No."},
    ]
    write_worker(session_root, FIX, **WORKER, dispositions=dispositions)
    end_result(session_root, env_of(FIX))
    result = on_origin(session_root, FIX)
    assert result["state"] == "failed"
    assert "finding 2" in result["error"]


def test_a_finding_answered_twice_ends_failed(session_root: Path, fix: str) -> None:
    dispositions = [
        {"finding": 0, "disposition": "addressed", "commit": fix},
        {"finding": 0, "disposition": "declined", "reason": "No."},
        {"finding": 1, "disposition": "declined", "reason": "No."},
    ]
    write_worker(session_root, FIX, **WORKER, dispositions=dispositions)
    end_result(session_root, env_of(FIX))
    result = on_origin(session_root, FIX)
    assert result["state"] == "failed"
    assert "finding 0" in result["error"]
    assert "twice" in result["error"]


def test_a_fix_whose_commit_is_not_on_the_pull_request_ends_failed(
    session_root: Path, fix: str
) -> None:
    stranger = "f" * 40
    dispositions = [
        {"finding": 0, "disposition": "addressed", "commit": stranger},
        {"finding": 1, "disposition": "declined", "reason": "No."},
    ]
    write_worker(session_root, FIX, **WORKER, dispositions=dispositions)
    end_result(session_root, env_of(FIX))
    result = on_origin(session_root, FIX)
    assert result["state"] == "failed"
    assert stranger in result["error"]
    assert "pandoscope/aet#262" in result["error"]


def test_a_fix_names_each_entry_with_its_status_on_main(session_root: Path) -> None:
    entries_fix(session_root)
    status = "fixed pandoscope/aet@abc1234"
    set_status_on_main(session_root, status)
    write_worker(session_root, ENTRIES_FIX, **WORKER)
    ended = end_result(session_root, env_of(ENTRIES_FIX))
    assert ended is not None
    assert ended.problems == []
    result = on_origin(session_root, ENTRIES_FIX)
    assert result["state"] == "complete"
    assert result["entries"] == [
        {"file": "review-x.yml", "finding": "0", "status": status}
    ]
    assert result["dispositions"] == []
    assert validate_result(result) == []


def test_a_fix_whose_entry_stays_open_on_main_ends_failed(session_root: Path) -> None:
    entries_fix(session_root)
    write_worker(session_root, ENTRIES_FIX, **WORKER)
    end_result(session_root, env_of(ENTRIES_FIX))
    result = on_origin(session_root, ENTRIES_FIX)
    assert result["state"] == "failed"
    assert "review-x.yml" in result["error"]
    assert "open" in result["error"]
    assert result["entries"] == [
        {"file": "review-x.yml", "finding": "0", "status": "open"}
    ]


def test_an_entry_marked_in_the_clone_alone_still_counts_as_given(
    session_root: Path,
) -> None:
    clone = entries_fix(session_root)
    path = clone / "dispositions" / "review-x.yml"
    path.write_text(OPEN_ENTRY.replace("status: open", "status: 'fixed x@abc1234'"))
    write_worker(session_root, ENTRIES_FIX, **WORKER)
    end_result(session_root, env_of(ENTRIES_FIX))
    result = on_origin(session_root, ENTRIES_FIX)
    assert result["state"] == "failed"
    assert result["entries"][0]["status"] == "open"


def test_a_fix_whose_work_list_cannot_be_read_ends_failed_naming_it(
    session_root: Path,
) -> None:
    pr_clone(session_root, "aet", 262)
    review = {**start_record(REVIEW, "reviewer"), "findings": "none"}
    waybill(session_root, FIX, FIX_ORDER, review=review, entry=False)
    write_worker(session_root, FIX, **WORKER, dispositions=[])
    ended = end_result(session_root, env_of(FIX))
    assert ended is not None
    result = on_origin(session_root, FIX)
    assert result["state"] == "failed"
    assert REVIEW in result["error"]
    assert validate_result(result) == []


@pytest.mark.parametrize(
    "dispositions",
    [[{"finding": "zero", "disposition": "maybe"}], "none"],
    ids=["list", "string"],
)
def test_off_schema_dispositions_stay_out_of_a_failed_end(
    session_root: Path, fix: str, dispositions: object
) -> None:
    write_worker(session_root, FIX, **WORKER, dispositions=dispositions)
    end_result(session_root, env_of(FIX))
    result = on_origin(session_root, FIX)
    assert result["state"] == "failed"
    assert "the worker's `dispositions` departs from the schema" in result["error"]
    assert "dispositions" not in result
    assert result["tickets_read"] == WORKER["tickets_read"]
    assert validate_result(result) == []


def test_a_fix_whose_commit_was_on_the_base_before_the_branch_ends_failed(
    session_root: Path, fix: str
) -> None:
    before = git(session_root / "aet", "rev-parse", "origin/main")
    dispositions = [
        {"finding": 0, "disposition": "addressed", "commit": before},
        {"finding": 1, "disposition": "declined", "reason": "No."},
    ]
    write_worker(session_root, FIX, **WORKER, dispositions=dispositions)
    end_result(session_root, env_of(FIX))
    result = on_origin(session_root, FIX)
    assert result["state"] == "failed"
    assert f"the commit {before} of finding 0" in result["error"]


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize(
    "branch", [f"order/{ENTRIES_FIX}", "main"], ids=["order-branch", "main"]
)
def test_a_broken_disposition_file_read_at_a_ref_is_named_with_its_commit(
    session_root: Path, branch: str
) -> None:
    clone = entries_fix(session_root)
    work = session_root.parent / "waybill-work"
    git(work, "switch", "-q", branch)
    (work / "dispositions" / "review-x.yml").write_text("order: review-x\n")
    git(work, "commit", "-q", "-am", "chore(dispositions): break the file")
    git(work, "push", "-q", str(origin_of(session_root)), branch)
    broken = git(work, "rev-parse", "HEAD")
    # The clone's tree holds a file that parses, so the end reads it at a ref.
    git(clone, "switch", "-q", "main")
    (clone / "results").mkdir(exist_ok=True)
    result = {**start_record(ENTRIES_FIX), **WORKER}
    (clone / "results" / f"{ENTRIES_FIX}.json").write_text(json.dumps(result))
    end_result(session_root, env_of(ENTRIES_FIX))
    error = on_origin(session_root, ENTRIES_FIX)["error"]
    assert f"review-x.yml at {broken[:7]} holds no list of `entries`" in error
