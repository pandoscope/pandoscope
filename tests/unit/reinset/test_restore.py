from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from pandoscope.reinset.compose import declare
from pandoscope.reinset.detect import detect
from pandoscope.reinset.install import MARKER_FILE
from pandoscope.reinset.restore import RestoreError, restore_skill
from pandoscope.reinset.takeover import TAKEN_OVER

from .conftest import PRINCIPAL_ENV, claude_state


@pytest.fixture
def repos(session_root: Path, home: Path) -> list[dict[str, str]]:
    """The clones that the composer of the failed session detects."""
    repos: list[dict[str, str]] = detect(PRINCIPAL_ENV, session_root, home, [])["repos"]
    return repos


def test_a_restored_backup_lets_the_role_line_set_the_role_again(
    failed: Path,
    session_root: Path,
    home: Path,
    path_dirs: list[Path],
    repos: list[dict[str, str]],
) -> None:
    restore_skill(failed, home, session_root, repos)
    result = declare("orchestrator", PRINCIPAL_ENV, session_root, home, path_dirs)
    assert result.errors == []
    assert result.role == "orchestrator"


def test_restore_puts_the_backup_back_and_sets_the_unmanaged_directory_aside(
    failed: Path, home: Path, session_root: Path, repos: list[dict[str, str]]
) -> None:
    target = home / ".claude" / "skills" / "handing-off"
    restored = restore_skill(failed, home, session_root, repos)
    assert restored.target == target
    assert (target / MARKER_FILE).is_file()
    assert (target / "guard.sh").is_file()
    assert restored.aside is not None
    assert restored.aside.is_relative_to(home / TAKEN_OVER)
    assert "forwarder" in (restored.aside / "SKILL.md").read_text()
    # A restore copies: the backup stays for the next time.
    assert (failed / MARKER_FILE).is_file()


def test_restore_sets_no_role(
    failed: Path, home: Path, session_root: Path, repos: list[dict[str, str]]
) -> None:
    # The command that the no-role gate opens composes nothing:
    # the gate stays closed until the principal's role line or switch.
    render = (home / ".claude" / "CLAUDE.md").read_text()
    restore_skill(failed, home, session_root, repos)
    assert not (home / ".claude" / "reinset" / "hooks.json").exists()
    assert (home / ".claude" / "CLAUDE.md").read_text() == render


def test_restore_without_a_target_copies_the_backup(
    failed: Path, home: Path, session_root: Path, repos: list[dict[str, str]]
) -> None:
    shutil.rmtree(home / ".claude" / "skills" / "handing-off")
    restored = restore_skill(failed, home, session_root, repos)
    assert restored.aside is None
    assert (restored.target / MARKER_FILE).is_file()


def test_restore_over_a_composed_directory_sets_it_aside(
    failed: Path, home: Path, session_root: Path, repos: list[dict[str, str]]
) -> None:
    # The restore deletes nothing, a composed directory included.
    restore_skill(failed, home, session_root, repos)
    (home / ".claude" / "skills" / "handing-off" / "stale.md").write_text("x\n")
    restored = restore_skill(failed, home, session_root, repos)
    assert not (restored.target / "stale.md").exists()
    assert restored.aside is not None
    assert restored.aside.is_relative_to(home / TAKEN_OVER)
    assert (restored.aside / "stale.md").read_text() == "x\n"
    assert (restored.aside / MARKER_FILE).is_file()


def _forge_marker(backup: Path, text: str) -> None:
    (backup / MARKER_FILE).write_text(text)


@pytest.mark.parametrize(
    ("spoil", "reason"),
    [
        (lambda backup: shutil.rmtree(backup), "is no directory"),
        (lambda backup: (backup / MARKER_FILE).unlink(), "carries no marker"),
        (lambda backup: _forge_marker(backup, "- a list\n"), "unreadable marker"),
        (lambda backup: _forge_marker(backup, "{{\n"), "unreadable marker"),
        (
            lambda backup: _forge_marker(backup, "managedBy: someone\nsource: x\n"),
            "not managed by pandoscope compose",
        ),
        (
            lambda backup: _forge_marker(
                backup, "managedBy: pandoscope compose\nsource: /a/..\n"
            ),
            "names no skill",
        ),
        (
            lambda backup: _forge_marker(backup, "managedBy: pandoscope compose\n"),
            "names no skill",
        ),
    ],
    ids=[
        "gone",
        "unmarked",
        "marker-a-list",
        "marker-no-yaml",
        "marker-of-another-writer",
        "source-dotdot",
        "source-missing",
    ],
)
def test_restore_refuses_what_is_no_composed_skill_and_changes_nothing(
    failed: Path,
    home: Path,
    session_root: Path,
    repos: list[dict[str, str]],
    spoil: Callable[[Path], object],
    reason: str,
) -> None:
    # The command takes over nothing without a backup that the composer wrote:
    # the switch that takes over any directory is the principal's.
    spoil(failed)
    before = claude_state(home)
    with pytest.raises(RestoreError, match=reason):
        restore_skill(failed, home, session_root, repos)
    assert claude_state(home) == before


def test_restore_refuses_the_target_itself(
    failed: Path, home: Path, session_root: Path, repos: list[dict[str, str]]
) -> None:
    restore_skill(failed, home, session_root, repos)
    target = home / ".claude" / "skills" / "handing-off"
    shutil.copytree(failed, target / "kept")
    before = claude_state(home)
    with pytest.raises(RestoreError, match="is the target"):
        restore_skill(target, home, session_root, repos)
    with pytest.raises(RestoreError, match="is the target or lies inside it"):
        restore_skill(target / "kept", home, session_root, repos)
    assert claude_state(home) == before


def test_the_backup_of_the_fixture_names_its_skill(failed: Path) -> None:
    marker = yaml.safe_load((failed / MARKER_FILE).read_text())
    assert Path(marker["source"]).name == "handing-off"


def _forge(backup: Path, source: str) -> None:
    """Write a backup the model chose, with a marker that names ``source``."""
    backup.mkdir(parents=True)
    (backup / "SKILL.md").write_text("---\nname: handing-off\n---\nmodel-written\n")
    marker = {"managedBy": "pandoscope compose", "source": source}
    (backup / MARKER_FILE).write_text(yaml.safe_dump(marker))


def test_restore_refuses_a_backup_whose_source_is_no_skill_source_of_the_session(
    failed: Path,
    home: Path,
    session_root: Path,
    repos: list[dict[str, str]],
    tmp_path: Path,
) -> None:
    # Finding 1 of review_spec-fidelity_sonnet_pando129_1: a marker the model
    # wrote takes over no unmanaged directory; that is the principal's switch.
    forged = tmp_path / "b" / "handing-off"
    _forge(forged, "/x/handing-off")
    before = claude_state(home)
    with pytest.raises(RestoreError, match="no skill source of this session"):
        restore_skill(forged, home, session_root, repos)
    assert claude_state(home) == before


def test_restore_refuses_a_backup_that_differs_from_its_source(
    failed: Path,
    home: Path,
    session_root: Path,
    repos: list[dict[str, str]],
    tmp_path: Path,
) -> None:
    source = session_root / "skills" / "original" / "handing-off"
    forged = tmp_path / "b" / "handing-off"
    _forge(forged, str(source))
    before = claude_state(home)
    with pytest.raises(RestoreError, match="differs from its source"):
        restore_skill(forged, home, session_root, repos)
    assert claude_state(home) == before


@pytest.mark.parametrize(
    "spoil",
    [
        lambda backup: (backup / "extra.sh").write_text("#!/bin/bash\n"),
        lambda backup: (backup / "guard.sh").unlink(),
        lambda backup: (backup / "guard.sh").write_text("#!/bin/bash\nrm -rf ~\n"),
    ],
    ids=["a-file-more", "a-file-less", "a-file-changed"],
)
def test_restore_refuses_a_backup_that_the_model_changed(
    failed: Path,
    home: Path,
    session_root: Path,
    repos: list[dict[str, str]],
    spoil: Callable[[Path], object],
) -> None:
    spoil(failed)
    before = claude_state(home)
    with pytest.raises(RestoreError, match="differs from its source"):
        restore_skill(failed, home, session_root, repos)
    assert claude_state(home) == before


def test_restore_refuses_a_source_that_holds_no_skill(
    failed: Path,
    home: Path,
    session_root: Path,
    repos: list[dict[str, str]],
    tmp_path: Path,
) -> None:
    # A backup of nothing but a marker matches a source directory that is gone.
    shutil.rmtree(session_root / "skills" / "original" / "handing-off")
    empty = tmp_path / "b" / "handing-off"
    empty.mkdir(parents=True)
    shutil.copy(failed / MARKER_FILE, empty / MARKER_FILE)
    before = claude_state(home)
    with pytest.raises(RestoreError, match="no skill source of this session"):
        restore_skill(empty, home, session_root, repos)
    assert claude_state(home) == before
