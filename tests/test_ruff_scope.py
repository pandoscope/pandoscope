"""
Ruff passes on the whole tree, with each vendored folder left to its owner.

The agentic template owns ``scripts/ci`` (#65),
and pandoscope/skills owns ``.agents/skills`` (#204).
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# Stamped by the agentic template, so their findings are fixed there.
VENDORED = ROOT / "scripts" / "ci"


def ruff(*arguments: str, cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    """
    Run the locked ruff.

    Args:
        arguments: Ruff's command line.
        cwd: Folder to run in.

    Returns:
        The finished run, whatever its exit code.

    """
    return subprocess.run(  # noqa: S603 - the test's own interpreter
        [sys.executable, "-m", "ruff", *arguments],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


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
    done = ruff("check", *options, ".")
    assert done.returncode == 0, f"code={done.returncode}\n{done.stdout}{done.stderr}"
    return done.stdout


def test_ruff_check_passes_on_the_whole_tree() -> None:
    ruff_check()


def test_ruff_check_skips_the_vendored_folder_and_reads_the_scripts_beside_it() -> None:
    checked = {Path(line) for line in ruff_check("--show-files").splitlines()}
    beside = set((ROOT / "scripts").glob("*.py"))
    assert beside
    assert beside <= checked
    assert not [path for path in checked if path.is_relative_to(VENDORED)]


def test_ruff_format_check_passes_on_the_whole_tree() -> None:
    done = ruff("format", "--check", ".")
    assert done.returncode == 0, f"code={done.returncode}\n{done.stdout}{done.stderr}"


def test_ruff_format_check_skips_the_vendored_skills_and_reads_the_repo_s_own(
    tmp_path: Path,
) -> None:
    """
    Run the repository's config over two unformatted skill files.

    The files are made here, so the result does not depend on what the
    vendored skills hold.
    """
    shutil.copy(ROOT / "pyproject.toml", tmp_path)
    vendored = Path(".agents/skills/some-skill/SKILL.md")
    own = Path("skills/some-skill/SKILL.md")
    for path in (vendored, own):
        (tmp_path / path).parent.mkdir(parents=True)
        (tmp_path / path).write_text("```python\nprint( 'unformatted' )\n```\n")

    done = ruff("format", "--check", "--no-cache", ".", cwd=tmp_path)

    report = f"code={done.returncode}\n{done.stdout}{done.stderr}"
    assert done.returncode == 1, report
    assert f" {own}:" in done.stdout, report
    assert str(vendored) not in done.stdout, report


@pytest.mark.xfail(strict=True)
def test_ruff_check_holds_the_stamped_glossary_check_to_every_rule(
    tmp_path: Path,
) -> None:
    """Break the same rules in the stamped script and in a script of this repo."""
    shutil.copy(ROOT / "pyproject.toml", tmp_path)
    (tmp_path / "scripts").mkdir()
    for name in ("check_shared_glossary.py", "own.py"):
        (tmp_path / "scripts" / name).write_text("import os\n\n\ndef f(): ...\n")

    done = ruff(
        "check", "--no-cache", "--output-format=concise", "scripts", cwd=tmp_path
    )

    report = f"code={done.returncode}\n{done.stdout}{done.stderr}"
    found: dict[str, set[str]] = {"check_shared_glossary.py": set(), "own.py": set()}
    for line in done.stdout.splitlines():
        path, _, finding = line.partition(":")
        if Path(path).name in found:
            found[Path(path).name].add(finding)
    assert found["own.py"], report
    assert found["check_shared_glossary.py"] == found["own.py"], report
