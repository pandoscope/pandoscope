"""The end of an implementer's result on a build, and its push (#168)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.reinset.receive import find_order
from pandoscope.reinset.result import validate_result
from pandoscope.reinset.result_end import ResultEndError, end_result, ended_result

from .conftest import fire, git, pr_clone
from .result_end_support import (
    BUILD,
    BUILD_BRANCH,
    BUILD_ORDER,
    CHECKOUT,
    REVIEWER,
    REVIEWER_ORDER,
    SESSION,
    WORKER,
    env_of,
    make_build,
    on_origin,
    origin_of,
    push_build,
    start_record,
    waybill,
    write_worker,
)


@pytest.fixture
def build(session_root: Path) -> Path:
    return make_build(session_root)


# --- the build pass ----------------------------------------------------------


def test_a_build_with_its_branch_and_pull_request_ends_complete(build: Path) -> None:
    head = push_build(build)
    write_worker(build, BUILD, **WORKER)
    ended = end_result(build, env_of(BUILD))
    assert ended is not None
    assert ended.problems == []
    result = on_origin(build, BUILD)
    assert result["state"] == "complete"
    assert result["branch"] == BUILD_BRANCH
    assert result["head"] == head
    assert result["pr"] == "pandoscope/aet#263"
    assert result["pass"] == "build"  # noqa: S105 — the pass, no password
    assert result["model_tier"] == "opus"
    assert result["tickets_read"] == WORKER["tickets_read"]
    assert validate_result(result) == []


def test_a_build_that_pushed_nothing_ends_failed_naming_the_branch(
    build: Path,
) -> None:
    write_worker(build, BUILD, **WORKER)
    ended = end_result(build, env_of(BUILD))
    assert ended is not None
    result = on_origin(build, BUILD)
    assert result["state"] == "failed"
    assert BUILD_BRANCH in result["error"]
    assert validate_result(result) == []


def test_a_build_pushed_without_a_pull_request_ends_failed(build: Path) -> None:
    head = push_build(build, pull=None)
    write_worker(build, BUILD, **WORKER)
    end_result(build, env_of(BUILD))
    result = on_origin(build, BUILD)
    assert result["state"] == "failed"
    assert result["head"] == head
    assert "no pull request" in result["error"]
    assert "pr" not in result


def test_a_branch_without_a_commit_over_the_base_ends_failed(build: Path) -> None:
    clone = build / "aet"
    git(clone, "push", "-q", "origin", f"origin/main:refs/heads/{BUILD_BRANCH}")
    write_worker(build, BUILD, **WORKER)
    end_result(build, env_of(BUILD))
    result = on_origin(build, BUILD)
    assert result["state"] == "failed"
    assert "no commit over main" in result["error"]


def test_a_worker_that_wrote_nothing_ends_failed_naming_each_missing_key(
    build: Path,
) -> None:
    push_build(build)
    ended = end_result(build, env_of(BUILD))
    assert ended is not None
    result = on_origin(build, BUILD)
    assert result["state"] == "failed"
    assert "`tickets_read`" in result["error"]
    assert "`discoveries`" in result["error"]
    assert len(ended.problems) == 2
    assert validate_result(result) == []


def test_a_worker_file_that_is_no_json_ends_failed_naming_it(build: Path) -> None:
    push_build(build)
    path = build / "waybill" / "results" / f"{BUILD}.json"
    path.write_text("{not json")
    end_result(build, env_of(BUILD))
    result = on_origin(build, BUILD)
    assert result["state"] == "failed"
    assert str(path) in result["error"]


def test_worker_keys_off_the_schema_end_failed_and_stay_out(build: Path) -> None:
    push_build(build)
    write_worker(build, BUILD, tickets_read=["#261"], discoveries=[])
    end_result(build, env_of(BUILD))
    result = on_origin(build, BUILD)
    assert result["state"] == "failed"
    assert "tickets_read/0" in result["error"]
    assert "tickets_read" not in result
    assert validate_result(result) == []


def test_an_off_schema_key_alone_stays_out_whatever_else_failed(
    build: Path,
) -> None:
    write_worker(build, BUILD, tickets_read=["#261"], discoveries=["a gap"])
    ended = end_result(build, env_of(BUILD))
    assert ended is not None
    result = on_origin(build, BUILD)
    assert result["state"] == "failed"
    assert BUILD_BRANCH in result["error"]
    assert "`tickets_read`" in result["error"]
    assert "tickets_read" not in result
    assert result["discoveries"] == ["a gap"]
    assert validate_result(result) == []


def test_the_start_fields_win_over_the_workers(build: Path) -> None:
    push_build(build)
    write_worker(
        build,
        BUILD,
        **WORKER,
        session_id="session_other",
        state="blocked",
        session_url="https://claude.ai/code/x",
    )
    end_result(build, env_of(BUILD))
    result = on_origin(build, BUILD)
    assert result["session_id"] == SESSION
    assert result["checkouts"] == [CHECKOUT]
    assert result["state"] == "complete"
    assert "session_url" not in result


# --- the push ----------------------------------------------------------------


def test_the_end_is_one_commit_over_the_start_that_changes_the_result_alone(
    build: Path,
) -> None:
    push_build(build)
    write_worker(build, BUILD, **WORKER)
    start = git(origin_of(build), "rev-parse", f"order/{BUILD}")
    ended = end_result(build, env_of(BUILD))
    assert ended is not None
    origin = origin_of(build)
    tip = git(origin, "rev-parse", f"order/{BUILD}")
    assert ended.pushed == tip
    assert git(origin, "rev-parse", f"{tip}~1") == start
    changed = git(origin, "diff", "--name-only", start, tip)
    assert changed == f"results/{BUILD}.json"


def test_an_end_that_origin_holds_already_pushes_nothing(build: Path) -> None:
    push_build(build)
    write_worker(build, BUILD, **WORKER)
    first = end_result(build, env_of(BUILD))
    second = end_result(build, env_of(BUILD))
    assert first is not None
    assert second is not None
    assert second.pushed is None
    assert git(origin_of(build), "rev-parse", f"order/{BUILD}") == first.pushed


def test_a_later_end_replaces_an_earlier_one(build: Path) -> None:
    write_worker(build, BUILD, **WORKER)
    end_result(build, env_of(BUILD))
    assert on_origin(build, BUILD)["state"] == "failed"
    push_build(build)
    end_result(build, env_of(BUILD))
    assert on_origin(build, BUILD)["state"] == "complete"


def test_the_end_leaves_the_clone_where_it_stands(build: Path) -> None:
    push_build(build)
    write_worker(build, BUILD, **WORKER)
    clone = build / "waybill"
    before = git(clone, "rev-parse", "HEAD")
    end_result(build, env_of(BUILD))
    assert git(clone, "rev-parse", "HEAD") == before
    assert git(clone, "worktree", "list").count("\n") == 0


# --- the sessions it leaves alone, and its errors -------------------------------


def test_a_session_without_an_order_ends_nothing(session_root: Path) -> None:
    assert end_result(session_root, {}) is None


def test_a_reviewer_result_is_left_to_the_review_driver(session_root: Path) -> None:
    pr_clone(session_root, "aet", 262)
    waybill(session_root, REVIEWER, REVIEWER_ORDER, role="reviewer")
    before = git(origin_of(session_root), "rev-parse", f"order/{REVIEWER}")
    assert end_result(session_root, env_of(REVIEWER)) is None
    after = git(origin_of(session_root), "rev-parse", f"order/{REVIEWER}")
    assert after == before


def test_another_sessions_result_is_an_error(build: Path) -> None:
    with pytest.raises(ResultEndError, match="session_other"):
        end_result(build, env_of(BUILD, "session_other"))


@pytest.mark.parametrize("remote", [None, "sess-fixture-0001"])
def test_a_session_the_harness_does_not_name_is_an_error(
    build: Path, remote: str | None
) -> None:
    env = fire(BUILD)
    if remote is not None:
        env["CLAUDE_CODE_REMOTE_SESSION_ID"] = remote
    with pytest.raises(ResultEndError, match="CLAUDE_CODE_REMOTE_SESSION_ID"):
        end_result(build, env)


def test_an_order_branch_without_a_start_record_is_an_error(build: Path) -> None:
    origin = origin_of(build)
    git(origin, "update-ref", f"refs/heads/order/{BUILD}", f"order/{BUILD}~1")
    with pytest.raises(ResultEndError, match="start record"):
        end_result(build, env_of(BUILD))


def test_a_subject_without_its_clone_ends_failed_naming_it(
    session_root: Path,
) -> None:
    waybill(session_root, BUILD, BUILD_ORDER)
    write_worker(session_root, BUILD, **WORKER)
    ended = end_result(session_root, env_of(BUILD))
    assert ended is not None
    result = on_origin(session_root, BUILD)
    assert result["state"] == "failed"
    assert "no clone" in result["error"]
    assert result["tickets_read"] == WORKER["tickets_read"]
    assert validate_result(result) == []


def test_a_subject_whose_origin_git_cannot_reach_ends_failed(build: Path) -> None:
    write_worker(build, BUILD, **WORKER)
    origin = build.parent / "aet-origin.git"
    origin.rename(build.parent / "aet-gone.git")
    end_result(build, env_of(BUILD))
    result = on_origin(build, BUILD)
    assert result["state"] == "failed"
    assert "cannot read the work" in result["error"]
    assert validate_result(result) == []


def test_a_push_that_origin_refuses_is_an_error(build: Path) -> None:
    push_build(build)
    write_worker(build, BUILD, **WORKER)
    hook = origin_of(build) / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho refused >&2\nexit 1\n")
    hook.chmod(0o755)
    with pytest.raises(ResultEndError, match="refused"):
        end_result(build, env_of(BUILD))


# --- the pure end ------------------------------------------------------------


def test_ended_result_returns_the_result_and_its_problems(build: Path) -> None:
    (build / "waybill" / "results" / f"{BUILD}.json").unlink()
    order = find_order(fire(BUILD), build)
    assert order is not None
    result, problems = ended_result(build, order, start_record(BUILD))
    assert result["state"] == "failed"
    assert problems[0].startswith("the worker wrote no result")
    assert result["error"] == "; ".join(problems)
