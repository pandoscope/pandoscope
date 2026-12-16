"""The commit that a folder's git clone has checked out (pandoscope#172)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.reinset.clone_head import CloneHead, NoClone, clone_head

from .conftest import git


def seeded_clone(path: Path) -> Path:
    """A git clone at ``path`` with one commit, and a folder ``skill`` in it."""
    (path / "skill").mkdir(parents=True)
    (path / "skill" / "SKILL.md").write_text("---\nname: skill\n---\n")
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "test@example.test")
    git(path, "config", "user.name", "test")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "chore: seed")
    return path


@pytest.mark.xfail(strict=True)
def test_a_folder_in_a_clone_names_the_clone_and_its_commit(tmp_path: Path) -> None:
    clone = seeded_clone(tmp_path / "skills")
    head = clone_head(clone / "skill")
    assert head == CloneHead(clone, git(clone, "rev-parse", "--short", "HEAD"))


@pytest.mark.xfail(strict=True)
def test_a_folder_in_no_clone_carries_what_git_said(tmp_path: Path) -> None:
    folder = tmp_path / "loose"
    folder.mkdir()
    head = clone_head(folder)
    assert isinstance(head, NoClone)
    assert "not a git repository" in head.complaint


@pytest.mark.xfail(strict=True)
def test_without_git_on_path_the_lookup_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clone = seeded_clone(tmp_path / "skills")
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    with pytest.raises(FileNotFoundError):
        clone_head(clone / "skill")
