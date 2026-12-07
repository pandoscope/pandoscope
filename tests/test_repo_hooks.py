"""
The repository's own hooks run its checks in CI (#87).

The template's `repo-hooks` hook runs `.pre-commit-config.local.yaml`
on every commit and in the `prek` job of CI, so a check defined there
turns `ci-ok` red when it fails.
"""

import shlex
import tomllib
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
LOCAL_CONFIG = ROOT / ".pre-commit-config.local.yaml"
UV_LOCK = ROOT / "uv.lock"
UV_RUN = ["uv", "run", "--locked"]


def repo_hooks() -> dict[str, dict[str, Any]]:
    """
    Read the hooks the local config defines.

    Returns:
        Each hook's mapping, keyed by its id.

    """
    config = yaml.safe_load(LOCAL_CONFIG.read_text())
    hooks: dict[str, dict[str, Any]] = {}
    for repo in config["repos"]:
        for hook in repo["hooks"]:
            hooks[hook["id"]] = hook
    return hooks


def command(hook_id: str) -> list[str]:
    """
    Split the entry of one hook into the command it runs after `uv run`.

    Args:
        hook_id: The id of a hook in the local config.

    Returns:
        The words of the entry that follow the `uv run --locked` prefix.

    Raises:
        KeyError: The local config defines no hook with this id.
        AssertionError: The entry does not start with `uv run --locked`.

    """
    words = shlex.split(repo_hooks()[hook_id]["entry"])
    assert words[: len(UV_RUN)] == UV_RUN, f"hook_id={hook_id} words={words}"
    return words[len(UV_RUN) :]


def locked_packages() -> set[str]:
    """
    Name every package `uv.lock` pins.

    Returns:
        The package names in the lock.

    """
    lock = tomllib.loads(UV_LOCK.read_text())
    return {package["name"] for package in lock["package"]}


def test_the_repo_hooks_run_ruff_check_over_src_and_tests() -> None:
    assert command("ruff-check") == ["ruff", "check", "src", "tests"]


def test_the_repo_hooks_check_the_format_of_src_and_tests() -> None:
    assert command("ruff-format") == ["ruff", "format", "--check", "src", "tests"]


def test_the_repo_hooks_run_mypy_on_the_files_pyproject_names() -> None:
    assert command("mypy") == ["mypy"]


def test_the_repo_hooks_run_the_test_suite_with_a_worker_per_core() -> None:
    assert command("pytest") == ["pytest", "-q", "-n", "auto"]


def test_the_plugin_that_runs_the_tests_in_parallel_is_in_uv_lock() -> None:
    assert "pytest-xdist" in locked_packages()


def test_a_plain_pytest_run_stays_serial() -> None:
    """Only the hook asks for workers: one test or a debugger runs in one process."""
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    addopts = pyproject["tool"]["pytest"]["ini_options"].get("addopts", "")
    if isinstance(addopts, list):
        addopts = " ".join(addopts)
    words = shlex.split(addopts)
    assert not [word for word in words if word.startswith(("-n", "--numprocesses"))]


def test_every_repo_hook_takes_its_tool_from_uv_lock() -> None:
    hooks = repo_hooks()
    assert hooks
    for hook_id in hooks:
        tool = command(hook_id)[0]
        assert tool in locked_packages(), f"hook_id={hook_id} tool={tool}"


def test_every_repo_hook_runs_once_over_the_whole_tree_on_commit() -> None:
    hooks = repo_hooks()
    assert hooks
    for hook_id, hook in hooks.items():
        assert hook["language"] == "system", f"hook_id={hook_id}"
        assert hook["pass_filenames"] is False, f"hook_id={hook_id}"
        assert "files" not in hook, f"hook_id={hook_id}"
        assert hook.get("stages", ["pre-commit"]) == ["pre-commit"], (
            f"hook_id={hook_id}"
        )
