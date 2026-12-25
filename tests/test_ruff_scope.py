"""``ruff check .`` passes, with the vendored scripts left to the template (#65)."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# Stamped by the agentic template, so their findings are fixed there.
VENDORED = ROOT / "scripts" / "ci"


def ruff_check(*options: str) -> str:
    """
    Run ``ruff check .`` from the repository root, with the locked ruff.

    Args:
        options: Options to put before the path.

    Returns:
        What ruff wrote to stdout.

    Raises:
        AssertionError: Ruff left with another code than 0.

    """
    done = subprocess.run(  # noqa: S603 - the test's own interpreter
        [sys.executable, "-m", "ruff", "check", *options, "."],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, f"code={done.returncode}\n{done.stdout}{done.stderr}"
    return done.stdout


@pytest.mark.xfail(strict=True)
def test_ruff_check_passes_on_the_whole_tree() -> None:
    ruff_check()


@pytest.mark.xfail(strict=True)
def test_ruff_check_skips_the_vendored_folder_and_reads_the_scripts_beside_it() -> None:
    checked = {Path(line) for line in ruff_check("--show-files").splitlines()}
    beside = set((ROOT / "scripts").glob("*.py"))
    assert beside
    assert beside <= checked
    assert not [path for path in checked if path.is_relative_to(VENDORED)]
