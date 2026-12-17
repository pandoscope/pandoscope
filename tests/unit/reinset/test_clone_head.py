"""The commit that a folder's git clone has checked out (pandoscope#172)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.reinset.clone_head import CloneHead, NoClone, NoCommit, clone_head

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


def test_a_folder_in_a_clone_names_the_clone_and_its_commit(tmp_path: Path) -> None:
    clone = seeded_clone(tmp_path / "skills")
    head = clone_head(clone / "skill")
    assert head == CloneHead(clone, git(clone, "rev-parse", "--short", "HEAD"))


def test_a_folder_in_no_clone_carries_what_git_said(tmp_path: Path) -> None:
    folder = tmp_path / "loose"
    folder.mkdir()
    head = clone_head(folder)
    assert isinstance(head, NoClone)
    assert "not a git repository" in head.complaint


def test_a_folder_in_a_clone_without_a_commit_names_the_clone(tmp_path: Path) -> None:
    # Finding 1 of review_spec-fidelity_sonnet_pando173_1: the folder was
    # reported in no clone when only the clone's commit could not be read.
    clone = tmp_path / "skills"
    (clone / "skill").mkdir(parents=True)
    git(clone, "init", "-q", "-b", "main")
    head = clone_head(clone / "skill")
    assert isinstance(head, NoCommit)
    assert head.root == clone
    assert "does not have any commits yet" in head.complaint
    assert "\n" not in head.complaint


def test_without_git_on_path_the_lookup_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clone = seeded_clone(tmp_path / "skills")
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    with pytest.raises(FileNotFoundError):
        clone_head(clone / "skill")
