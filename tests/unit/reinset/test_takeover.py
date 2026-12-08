from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.reinset.takeover import TAKEN_OVER, Aside


@pytest.mark.xfail(strict=True, reason="red: Aside is a stub")
def test_keep_moves_a_directory_aside_under_its_place_below_claude(home: Path) -> None:
    target = home / ".claude" / "skills" / "handing-off"
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text("hand-written\n")
    aside = Aside(home).keep(target)
    assert not target.exists()
    assert (aside / "SKILL.md").read_text() == "hand-written\n"
    assert aside.parent.parent.parent == home / TAKEN_OVER
    assert aside.parts[-2:] == ("skills", "handing-off")


@pytest.mark.xfail(strict=True, reason="red: Aside is a stub")
def test_one_run_keeps_every_target_beside_the_others(home: Path) -> None:
    render = home / ".claude" / "CLAUDE.md"
    render.write_text("hand-written\n")
    skill = home / ".claude" / "skills" / "grilling"
    skill.mkdir(parents=True)
    run = Aside(home)
    kept_render = run.keep(render)
    kept_skill = run.keep(skill)
    assert kept_render.read_text() == "hand-written\n"
    assert kept_render.parent == kept_skill.parent.parent


@pytest.mark.xfail(strict=True, reason="red: Aside is a stub")
def test_an_aside_that_keeps_nothing_writes_nothing(home: Path) -> None:
    Aside(home)
    assert not (home / TAKEN_OVER).exists()


@pytest.mark.xfail(strict=True, reason="red: Aside is a stub")
def test_keeping_a_path_twice_in_one_run_raises_and_moves_nothing(home: Path) -> None:
    target = home / ".claude" / "skills" / "handing-off"
    target.mkdir(parents=True)
    run = Aside(home)
    run.keep(target)
    target.mkdir()
    (target / "SKILL.md").write_text("second\n")
    with pytest.raises(FileExistsError, match="handing-off"):
        run.keep(target)
    assert (target / "SKILL.md").read_text() == "second\n"


@pytest.mark.xfail(strict=True, reason="red: Aside is a stub")
def test_a_path_outside_claude_is_refused(home: Path, tmp_path: Path) -> None:
    stranger = tmp_path / "elsewhere"
    stranger.mkdir()
    with pytest.raises(ValueError, match="elsewhere"):
        Aside(home).keep(stranger)
    assert stranger.is_dir()
