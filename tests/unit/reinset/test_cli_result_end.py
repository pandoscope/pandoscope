"""`pandoscope result end`: what it prints and how it exits (#168)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.cli import main

from .conftest import fire, git
from .result_end_support import (
    BUILD,
    WORKER,
    env_of,
    make_build,
    origin_of,
    push_build,
    write_worker,
)


@pytest.fixture
def build(session_root: Path) -> Path:
    return make_build(session_root)


# --- `pandoscope result end` ---------------------------------------------------


def run_end(
    session_root: Path, env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> int:
    for key in (*fire("x"), "CLAUDE_CODE_REMOTE_SESSION_ID"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return main(["result", "end", "--session-root", str(session_root)])


@pytest.mark.xfail(strict=True)
def test_result_end_prints_the_state_and_the_commit_and_exits_0(
    build: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    push_build(build)
    write_worker(build, BUILD, **WORKER)
    assert run_end(build, env_of(BUILD), monkeypatch) == 0
    tip = git(origin_of(build), "rev-parse", f"order/{BUILD}")
    assert capsys.readouterr().out == (
        f"result end: {BUILD}: complete, pushed {tip[:7]} to order/{BUILD}\n"
    )
    assert run_end(build, env_of(BUILD), monkeypatch) == 0
    assert capsys.readouterr().out == (
        f"result end: {BUILD}: complete, order/{BUILD} holds it already\n"
    )


@pytest.mark.xfail(strict=True)
def test_result_end_exits_2_on_a_failed_end_and_prints_each_problem(
    build: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    push_build(build)
    assert run_end(build, env_of(BUILD), monkeypatch) == 2
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith(f"result end: {BUILD}: failed, pushed ")
    assert len(out) == 3
    assert out[1].startswith(f"result end: {BUILD}: failed because the worker")
    assert "`tickets_read`" in out[1]
    assert "`discoveries`" in out[2]


@pytest.mark.xfail(strict=True)
def test_result_end_exits_1_and_names_what_kept_it_from_ending(
    build: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_end(build, env_of(BUILD, "session_other"), monkeypatch) == 1
    out = capsys.readouterr().out
    assert out.startswith("result end: cannot end the result: ")
    assert "session_other" in out


@pytest.mark.xfail(strict=True)
def test_result_end_exits_1_on_an_order_it_cannot_read(
    session_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run_end(session_root, env_of(BUILD), monkeypatch) == 1
    assert "is missing" in capsys.readouterr().out


@pytest.mark.xfail(strict=True)
def test_result_end_prints_nothing_without_an_implementer_order(
    session_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run_end(session_root, {}, monkeypatch) == 0
    assert capsys.readouterr().out == ""
