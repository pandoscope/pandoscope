from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from pandoscope.reinset.compose import compose, declare
from pandoscope.reinset.install import MARKER_FILE
from pandoscope.reinset.restore import RestoreError, restore_skill
from pandoscope.reinset.takeover import TAKEN_OVER

from .conftest import PRINCIPAL_ENV, bundle_sources, swap_by_hand

RED = pytest.mark.xfail(strict=True, reason="red: restore_skill is a stub")


def _state(home: Path) -> dict[str, bytes]:
    claude = home / ".claude"
    return {
        str(path.relative_to(claude)): path.read_bytes()
        for path in sorted(claude.rglob("*"))
        if path.is_file()
    }


@pytest.fixture
def failed(
    session_root: Path, home: Path, path_dirs: list[Path], tmp_path: Path
) -> Path:
    """
    The session of pandoscope#127 after its compaction; returns the backup.

    The orchestrator's handing-off was backed up and replaced by hand,
    and the composition after the compaction left the session without a role.
    """
    bundle_sources(session_root)
    declare("orchestrator", PRINCIPAL_ENV, session_root, home, path_dirs)
    backup = tmp_path / "backup" / "handing-off"
    swap_by_hand(home, "handing-off", backup)
    assert compose(PRINCIPAL_ENV, session_root, home, path_dirs).role is None
    return backup


@RED
def test_a_restored_backup_lets_the_role_line_set_the_role_again(
    failed: Path, session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    restore_skill(failed, home)
    result = declare("orchestrator", PRINCIPAL_ENV, session_root, home, path_dirs)
    assert result.errors == []
    assert result.role == "orchestrator"


@RED
def test_restore_puts_the_backup_back_and_sets_the_unmanaged_directory_aside(
    failed: Path, home: Path
) -> None:
    target = home / ".claude" / "skills" / "handing-off"
    restored = restore_skill(failed, home)
    assert restored.target == target
    assert (target / MARKER_FILE).is_file()
    assert (target / "guard.sh").is_file()
    assert restored.aside is not None
    assert restored.aside.is_relative_to(home / TAKEN_OVER)
    assert "forwarder" in (restored.aside / "SKILL.md").read_text()
    # A restore copies: the backup stays for the next time.
    assert (failed / MARKER_FILE).is_file()


@RED
def test_restore_sets_no_role(failed: Path, home: Path, tmp_path: Path) -> None:
    # The command that the no-role gate opens composes nothing:
    # the gate stays closed until the principal's role line or switch.
    render = (home / ".claude" / "CLAUDE.md").read_text()
    restore_skill(failed, home)
    assert not (home / ".claude" / "reinset" / "hooks.json").exists()
    assert (home / ".claude" / "CLAUDE.md").read_text() == render


@RED
def test_restore_without_a_target_copies_the_backup(failed: Path, home: Path) -> None:
    shutil.rmtree(home / ".claude" / "skills" / "handing-off")
    restored = restore_skill(failed, home)
    assert restored.aside is None
    assert (restored.target / MARKER_FILE).is_file()


@RED
def test_restore_over_a_composed_directory_replaces_it(
    failed: Path, home: Path
) -> None:
    restore_skill(failed, home)
    (home / ".claude" / "skills" / "handing-off" / "stale.md").write_text("x\n")
    restored = restore_skill(failed, home)
    assert restored.aside is None
    assert not (restored.target / "stale.md").exists()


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
@RED
def test_restore_refuses_what_is_no_composed_skill_and_changes_nothing(
    failed: Path, home: Path, spoil: Callable[[Path], object], reason: str
) -> None:
    # The command takes over nothing without a backup that the composer wrote:
    # the switch that takes over any directory is the principal's.
    spoil(failed)
    before = _state(home)
    with pytest.raises(RestoreError, match=reason):
        restore_skill(failed, home)
    assert _state(home) == before


@RED
def test_restore_refuses_the_target_itself(failed: Path, home: Path) -> None:
    restore_skill(failed, home)
    target = home / ".claude" / "skills" / "handing-off"
    shutil.copytree(failed, target / "kept")
    before = _state(home)
    with pytest.raises(RestoreError, match="is the target"):
        restore_skill(target, home)
    with pytest.raises(RestoreError, match="is the target or lies inside it"):
        restore_skill(target / "kept", home)
    assert _state(home) == before


def test_the_backup_of_the_fixture_names_its_skill(failed: Path) -> None:
    marker = yaml.safe_load((failed / MARKER_FILE).read_text())
    assert Path(marker["source"]).name == "handing-off"
