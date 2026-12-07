"""
Git in the tests runs on a configuration the tests own (#107).

The tests make commits in throwaway repositories, directly and through the
code they test. Without this file git would read the configuration of
whoever runs them: a global ``commit.gpgsign = true`` signs every test commit
with that person's key, and the commits carry their name and address.

The environment is set when pytest imports this file, before it imports any
test module or fixture, so module-level code and session fixtures run git on
it too. Each process that imports this file sets it up for itself: a worker
of a parallel run gets its own copy.

A test that needs signing or any other setting sets it up itself, in its own
repository's config or in a global config file of its own
(``monkeypatch.setenv("GIT_CONFIG_GLOBAL", ...)``); this file is shared by
every test of the process.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import MutableMapping
from pathlib import Path

import pytest

# The identity on every commit a test makes, unless the test sets another.
TEST_NAME = "Pandoscope Tests"
TEST_EMAIL = "tests@example.test"

# Every setting git reads in a test, besides the test repository's own.
# The global ignore and attributes files default to ~/.config/git/, which
# GIT_CONFIG_GLOBAL does not cover: they would change what `git add` takes.
# The default branch is fixed so that git's version does not decide it.
GIT_CONFIG = f"""\
[user]
\tname = {TEST_NAME}
\temail = {TEST_EMAIL}
[commit]
\tgpgsign = false
[tag]
\tgpgsign = false
[core]
\texcludesFile = {os.devnull}
\tattributesFile = {os.devnull}
[init]
\tdefaultBranch = main
"""


def own_git_environment(environ: MutableMapping[str, str], directory: Path) -> Path:
    """
    Make ``environ`` run git on the tests' configuration alone.

    Writes ``GIT_CONFIG`` to ``directory/gitconfig``, points
    ``GIT_CONFIG_GLOBAL`` at it and turns the system configuration off.
    Before that it drops every variable that starts with ``GIT_``: each one
    is git's own (git(1), ENVIRONMENT), and none may come from the shell or
    the git hook that started the run. By family:

    - ``GIT_DIR``, ``GIT_WORK_TREE``, ``GIT_INDEX_FILE``, ``GIT_COMMON_DIR``,
      ``GIT_OBJECT_DIRECTORY`` and their kin point git at another repository
      than the test's. A pre-commit hook exports ``GIT_INDEX_FILE``.
    - ``GIT_AUTHOR_*`` and ``GIT_COMMITTER_*`` put another name, address or
      date on a test's commit, and the org's signer refuses a run that sets
      them, so a test of ``apply`` would fail on the caller's shell.
    - ``GIT_CONFIG_COUNT`` with ``GIT_CONFIG_KEY_<n>`` and
      ``GIT_CONFIG_VALUE_<n>``, ``GIT_CONFIG_PARAMETERS`` (what ``git -c``
      hands to the programs it starts) and ``GIT_CONFIG`` add settings
      beside the tests' file. ``GIT_CONFIG_SYSTEM`` names a system file.
    - ``GIT_EDITOR``, ``GIT_SEQUENCE_EDITOR``, ``GIT_PAGER``,
      ``GIT_ASKPASS``, ``GIT_SSH*`` and ``GIT_TEMPLATE_DIR`` start the
      caller's programs or copy the caller's hooks into a new repository.
    - ``GIT_TRACE*`` writes to stderr, which some tests read. A person who
      debugs a test sets it inside that test.

    ``EMAIL`` stays: git reads it only when ``user.email`` is unset, and the
    tests' file sets it. ``HOME`` stays: git reads no file below it once
    ``GIT_CONFIG_GLOBAL`` names one, and some tests set it themselves.

    Returns the configuration file.
    """
    for name in [name for name in environ if name.startswith("GIT_")]:
        del environ[name]
    config = directory / "gitconfig"
    config.write_text(GIT_CONFIG)
    environ["GIT_CONFIG_GLOBAL"] = str(config)
    environ["GIT_CONFIG_NOSYSTEM"] = "1"
    return config


# Set here, not in a fixture or hook: pytest imports this file before the
# conftest files below it and before any test module.
GIT_HOME = Path(tempfile.mkdtemp(prefix="pandoscope-tests-git-"))
own_git_environment(os.environ, GIT_HOME)


def pytest_unconfigure(config: pytest.Config) -> None:
    """Remove the directory that holds the tests' git configuration."""
    shutil.rmtree(GIT_HOME)
