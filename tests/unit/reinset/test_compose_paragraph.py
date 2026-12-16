"""The composer puts the paragraph a skill brings into the role (pandoscope#167)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from pandoscope.reinset.compose import compose, declare

from .conftest import ENV_RUN7_FIRED, TURN_END, git
from .test_compose import (
    IMPLEMENT_FIRE,
    IMPLEMENT_NAME,
    IMPLEMENTER_ORDER,
    PRINCIPAL,
    _bundles,
    write_pass_and_order,
)


def test_the_composed_role_carries_the_paragraph_its_skill_brings_and_names_it(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    # pandoscope#167: the composer reads the paragraph from the skill's source.
    _bundles(session_root)
    write_pass_and_order(session_root, IMPLEMENTER_ORDER, IMPLEMENT_NAME)
    result = compose(
        {**ENV_RUN7_FIRED, **IMPLEMENT_FIRE}, session_root, home, path_dirs
    )
    assert result.errors == []
    source = session_root / "skills/original/thread-ledger/role-paragraph.md"
    assert (
        result.render_text.count(f"<!-- from the thread-ledger skill: {source} -->")
        == 1
    )
    assert " ".join(result.render_text.split()).count(TURN_END) == 1
    assert "{paragraph:" not in result.render_text


def test_a_skill_that_leaves_the_slot_empty_is_a_composer_error(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _bundles(session_root)
    (session_root / "skills/original/thread-ledger/role-paragraph.md").unlink()
    write_pass_and_order(session_root, IMPLEMENTER_ORDER, IMPLEMENT_NAME)
    result = compose(
        {**ENV_RUN7_FIRED, **IMPLEMENT_FIRE}, session_root, home, path_dirs
    )
    assert result.role is None
    assert any("'thread-ledger' brings no paragraph" in e for e in result.errors)
    assert "COMPOSER ERROR" in result.render_text


def test_a_profile_that_repeats_its_skill_s_paragraph_is_a_composer_error(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    # pandoscope#167: meta's profile replaces the shipped one whole,
    # and it may not carry the paragraph either.
    _bundles(session_root)
    override = session_root / "meta" / "reinset" / "profiles" / "implementer.yml"
    override.parent.mkdir(parents=True)
    override.write_text(
        yaml.safe_dump(
            {
                "role": "implementer",
                "stores": {"required": [], "optional": []},
                "subagents": [],
                "skills": ["thread-ledger"],
                "prose": f"Ship.\n\n{TURN_END}\n",
            }
        )
    )
    write_pass_and_order(session_root, IMPLEMENTER_ORDER, IMPLEMENT_NAME)
    result = compose(
        {**ENV_RUN7_FIRED, **IMPLEMENT_FIRE}, session_root, home, path_dirs
    )
    assert result.role is None
    assert any(
        str(override) in e and "repeats" in e and "thread-ledger" in e
        for e in result.errors
    ), result.errors


def test_a_stale_skills_clone_names_its_folder_commit_and_next_step(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    # pandoscope#172: the skills clone stood at a commit before the paragraph,
    # and the error named only the profile.
    _bundles(session_root)
    clone = session_root / "skills"
    folder = clone / "original" / "thread-ledger"
    (folder / "role-paragraph.md").unlink()
    git(clone, "init", "-q", "-b", "main")
    git(clone, "config", "user.email", "test@example.test")
    git(clone, "config", "user.name", "test")
    git(clone, "add", "-A")
    git(clone, "commit", "-q", "-m", "chore: before the paragraph")
    write_pass_and_order(session_root, IMPLEMENTER_ORDER, IMPLEMENT_NAME)
    result = compose(
        {**ENV_RUN7_FIRED, **IMPLEMENT_FIRE}, session_root, home, path_dirs
    )
    assert result.role is None
    commit = git(clone, "rev-parse", "--short", "HEAD")
    words = " ".join(result.render_text.split())
    assert f"the skill folder {folder} holds no role-paragraph.md" in words
    assert f"its clone {clone} has the commit {commit} checked out" in words
    assert "; bring that clone up to date, then declare the role again" in words


def test_without_git_on_path_an_empty_slot_still_names_folder_cause_and_step(
    session_root: Path,
    home: Path,
    path_dirs: list[Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Finding 0 of review_spec-fidelity_sonnet_pando173_1: without git the
    # lookup of the clone raised, and no composer error named the folder.
    _bundles(session_root)
    folder = session_root / "skills" / "original" / "thread-ledger"
    (folder / "role-paragraph.md").unlink()
    compose(PRINCIPAL, session_root, home, path_dirs)
    monkeypatch.setenv("PATH", str(session_root / "no-git"))
    result = declare("orchestrator", PRINCIPAL, session_root, home, path_dirs)
    assert result.role is None
    words = " ".join(result.render_text.split())
    assert f"the skill folder {folder} holds no role-paragraph.md" in words
    assert "the commit of its clone is unknown: git is not on PATH" in words
    assert (
        "; bring the clone that holds that folder up to date, "
        "then declare the role again" in words
    )
