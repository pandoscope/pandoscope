"""The principal's safety switch, ``pandoscope compose --force`` (pandoscope#127)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.reinset.compose import compose, declare
from pandoscope.reinset.install import MARKER_FILE
from pandoscope.reinset.render import MARKER
from pandoscope.reinset.role import RoleRefused
from pandoscope.reinset.takeover import TAKEN_OVER

from .conftest import ENV_RUN5_UI, PRINCIPAL_ENV, bundle_sources, claude_state

RED = pytest.mark.xfail(strict=True, reason="red: compose ignores force")
HANDING_OFF = Path(".claude") / "skills" / "handing-off"


@RED
def test_the_switch_composes_the_declared_role_over_an_unmanaged_directory(
    failed: Path, session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    result = declare(
        "orchestrator", PRINCIPAL_ENV, session_root, home, path_dirs, force=True
    )
    assert result.errors == []
    assert result.role == "orchestrator"
    assert result.hooks_path.is_file()
    assert (home / HANDING_OFF / MARKER_FILE).is_file()
    (entry,) = result.answers["taken_over"]
    assert entry["target"] == str(home / HANDING_OFF)
    aside = Path(entry["aside"])
    assert aside.is_relative_to(home / TAKEN_OVER)
    assert "forwarder" in (aside / "SKILL.md").read_text()


@RED
def test_the_switch_recovers_a_session_whose_role_no_role_line_sets(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    # A session whose role comes from its environment or an order
    # refuses a role line; the switch composes from the session's own source.
    bundle_sources(session_root)
    env = {**ENV_RUN5_UI, "REINSET_ROLE": "implementer"}
    target = home / HANDING_OFF
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text("hand-written\n")
    assert compose(env, session_root, home, path_dirs).role is None
    result = compose(env, session_root, home, path_dirs, force=True)
    assert result.role == "implementer"
    assert result.answers["resolved"]["role_source"] == "environment"


@RED
def test_the_switch_takes_over_an_unmanaged_render(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    render = home / ".claude" / "CLAUDE.md"
    render.write_text("hand-written\n")
    result = compose(ENV_RUN5_UI, session_root, home, path_dirs, force=True)
    assert render.read_text().startswith(MARKER)
    (entry,) = result.answers["taken_over"]
    assert entry["target"] == str(render)
    assert Path(entry["aside"]).read_text() == "hand-written\n"


def test_the_switch_does_not_lift_a_refusal_of_the_role_line(
    failed: Path, session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    # The switch takes over directories; it gives no role that the
    # role line may not set, so it opens no gate of its own.
    before = claude_state(home)
    with pytest.raises(RoleRefused, match="only a session that the principal started"):
        declare("orchestrator", ENV_RUN5_UI, session_root, home, path_dirs, force=True)
    assert claude_state(home) == before


@RED
def test_without_the_switch_the_answers_take_over_nothing(
    failed: Path, session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    result = compose(PRINCIPAL_ENV, session_root, home, path_dirs)
    assert result.role is None
    assert result.answers["taken_over"] == []
    assert "forwarder" in (home / HANDING_OFF / "SKILL.md").read_text()


@RED
def test_the_render_names_what_the_switch_took_over(
    failed: Path, session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    result = declare(
        "orchestrator", PRINCIPAL_ENV, session_root, home, path_dirs, force=True
    )
    (entry,) = result.answers["taken_over"]
    assert f"{entry['target']} → {entry['aside']}" in result.render_text
