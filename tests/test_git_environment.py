"""
Git in the tests reads the tests' configuration, not the caller's (#107).

`tests/conftest.py` sets it up. These tests check what git does with it:
in this run, and in a run started from an environment that asks for the
caller's name, signing with a program that fails, and another repository.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
TESTS_IDENTITY = "Pandoscope Tests <tests@example.test>"


def git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> str:
    """
    Run git in ``cwd`` and return its stdout.

    Raises CalledProcessError when git exits non-zero.
    """
    done = subprocess.run(  # noqa: S603 - a test's own git commands
        ["git", *args],  # noqa: S607
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout


def commit_a_file(repo: Path) -> None:
    """Make ``repo`` a repository with one commit."""
    git(repo, "init", "-q")
    (repo / "file.txt").write_text("text\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: a commit")


def origins(listing: str) -> set[str]:
    """Return where each setting of a ``git config --list --show-origin`` comes from."""
    return {line.split("\t", 1)[0] for line in listing.splitlines()}


def keys(listing: str) -> set[str]:
    """Return the keys of a ``git config --list --show-origin``."""
    return {line.split("\t", 1)[1].split("=", 1)[0] for line in listing.splitlines()}


def test_a_commit_in_a_test_carries_the_tests_name_and_no_signature(
    tmp_path: Path,
) -> None:
    commit_a_file(tmp_path)
    names = git(tmp_path, "log", "-1", "--format=%an <%ae>%n%cn <%ce>")
    assert names.splitlines() == [TESTS_IDENTITY, TESTS_IDENTITY]
    header = git(tmp_path, "cat-file", "-p", "HEAD").split("\n\n", 1)[0]
    assert not any(line.startswith("gpgsig") for line in header.splitlines())


def test_git_in_a_test_reads_no_setting_but_the_tests_and_the_repositorys(
    tmp_path: Path,
) -> None:
    commit_a_file(tmp_path)
    listing = git(tmp_path, "config", "--list", "--show-origin")
    tests_file = f"file:{os.environ['GIT_CONFIG_GLOBAL']}"
    assert origins(listing) == {tests_file, "file:.git/config"}


def test_a_new_repository_starts_on_main(tmp_path: Path) -> None:
    commit_a_file(tmp_path)
    assert git(tmp_path, "branch", "--show-current").strip() == "main"


# A test module run in a pytest of its own. It records what git saw at its
# import and in a test that commits, in the file that FACTS names.
INNER_TEST = """\
import json
import os
import subprocess
from pathlib import Path


def git(cwd, *args):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


AT_IMPORT = git(Path.cwd(), "config", "--list", "--show-origin")


def test_commit(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "file.txt").write_text("text\\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "chore: a commit")
    facts = {
        "at_import": AT_IMPORT,
        "in_test": git(tmp_path, "config", "--list", "--show-origin"),
        "names": git(tmp_path, "log", "-1", "--format=%an <%ae>%n%cn <%ce>"),
        "commit": git(tmp_path, "cat-file", "-p", "HEAD"),
        "global": os.environ["GIT_CONFIG_GLOBAL"],
        "variables": sorted(n for n in os.environ if n.startswith("GIT_")),
    }
    Path(os.environ["FACTS"]).write_text(json.dumps(facts))
"""

# What a caller's environment can carry. Every setting it adds has a key
# under `outside.`, so the run can tell whether git saw it.
OUTSIDE_CONFIG = """\
[user]
\tname = Outside Person
\temail = outside@example.test
[commit]
\tgpgsign = true
[gpg]
\tprogram = false
[outside]
\tfile = yes
"""


def outside_environment(tmp_path: Path) -> dict[str, str]:
    """
    Return the environment of a caller whose git would refuse to commit.

    Its global and system files ask for signing with ``false``, which always
    fails; its variables name another identity, more settings, and another
    repository and index.
    """
    config = tmp_path / "outside.gitconfig"
    config.write_text(OUTSIDE_CONFIG)
    env = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    del env["GIT_CONFIG_NOSYSTEM"]
    env.update(
        {
            "GIT_CONFIG_GLOBAL": str(config),
            "GIT_CONFIG_SYSTEM": str(config),
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "outside.count",
            "GIT_CONFIG_VALUE_0": "yes",
            "GIT_CONFIG_PARAMETERS": "'outside.parameter'='yes'",
            "GIT_AUTHOR_NAME": "Outside Person",
            "GIT_AUTHOR_EMAIL": "outside@example.test",
            "GIT_COMMITTER_NAME": "Outside Person",
            "GIT_COMMITTER_EMAIL": "outside@example.test",
            "GIT_DIR": str(tmp_path / "elsewhere.git"),
            "GIT_INDEX_FILE": str(tmp_path / "elsewhere.index"),
        }
    )
    return env


@pytest.fixture(scope="module")
def outside_run(tmp_path_factory: pytest.TempPathFactory) -> dict[str, object]:
    """
    Run ``INNER_TEST`` with the tests' conftest, from ``outside_environment``.

    Returns what the inner test recorded.
    Raises AssertionError, with pytest's output, when the inner run fails.
    """
    tmp_path = tmp_path_factory.mktemp("outside")
    inner = tmp_path / "inner"
    inner.mkdir()
    (inner / "test_inner.py").write_text(INNER_TEST)
    facts = tmp_path / "facts.json"
    env = outside_environment(tmp_path)
    env["PYTHONPATH"] = str(TESTS)
    env["FACTS"] = str(facts)
    # `-p conftest` loads tests/conftest.py, found through PYTHONPATH, as
    # pytest loads it for the suite: before any test module.
    command = [sys.executable, "-m", "pytest", "-q", "-p", "conftest"]
    done = subprocess.run(  # noqa: S603 - the test's own interpreter
        [*command, "--basetemp", str(tmp_path / "basetemp")],
        cwd=inner,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    found: dict[str, object] = json.loads(facts.read_text())
    return found


def test_a_run_from_a_caller_who_signs_with_a_failing_program_commits_unsigned(
    outside_run: dict[str, object],
) -> None:
    assert str(outside_run["names"]).splitlines() == [TESTS_IDENTITY] * 2
    header = str(outside_run["commit"]).split("\n\n", 1)[0]
    assert not any(line.startswith("gpgsig") for line in header.splitlines())


def test_a_run_from_a_caller_with_settings_of_its_own_sees_none_of_them(
    outside_run: dict[str, object],
) -> None:
    tests_file = f"file:{outside_run['global']}"
    at_import = str(outside_run["at_import"])
    in_test = str(outside_run["in_test"])
    assert origins(at_import) == {tests_file}
    assert origins(in_test) == {tests_file, "file:.git/config"}
    seen = keys(at_import) | keys(in_test)
    assert not [key for key in seen if key.startswith("outside.")]
    assert outside_run["variables"] == ["GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM"]
