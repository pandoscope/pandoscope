"""The probe state: a state beside the role, outward writes closed (pandoscope#70)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pandoscope.reinset.compose import compose, declare
from pandoscope.reinset.render import NO_ROLE_HEADING
from pandoscope.reinset.role import WORKER_CLOSED_TOOLS, ProbeRefused, RoleRefused

from .conftest import ENV_RUN5_UI, ENV_RUN7_FIRED
from .test_compose import (
    IMPLEMENT_FIRE,
    IMPLEMENT_NAME,
    ORDER_IMPLEMENTER,
    PRINCIPAL,
    _bundles,
    _state,
    write_pass_and_order,
)

BRANCH = "dojo/handoff-run1-probe"
PRIVACY_RULE = (
    "Never read, print or store a session id, email, uuid, token or store URL."
)
DECLARABLE_ROLES = ("orchestrator", "implementer")
# Write tools of the GitHub MCP server, one of each kind of write.
GITHUB_WRITES = (
    "mcp__github__add_issue_comment",
    "mcp__github__create_branch",
    "mcp__github__create_or_update_file",
    "mcp__github__create_pull_request",
    "mcp__github__issue_write",
    "mcp__github__merge_pull_request",
    "mcp__github__pull_request_review_write",
    "mcp__github__push_files",
)
GITHUB_READS = ("mcp__github__issue_read", "mcp__github__pull_request_read")


def _gate(home: Path) -> dict[str, object]:
    hooks = json.loads((home / ".claude" / "reinset" / "hooks.json").read_text())
    gate: dict[str, object] = hooks["gate"]
    return gate


# A session that another session created reads `remote` with one
# repository at most; a Routine's session reads `remote_trigger`.
@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
@pytest.mark.parametrize("env", [ENV_RUN5_UI, ENV_RUN7_FIRED], ids=["created", "fired"])
@pytest.mark.parametrize("role", DECLARABLE_ROLES)
def test_a_probe_line_sets_the_role_and_the_probe_state_in_any_session(
    session_root: Path,
    home: Path,
    path_dirs: list[Path],
    role: str,
    env: dict[str, str],
) -> None:
    _bundles(session_root)
    result = declare(role, env, session_root, home, path_dirs, probe=BRANCH)
    assert result.errors == []
    assert result.role == role
    assert result.answers["resolved"]["probe"] == BRANCH
    assert result.render_text.startswith(f"# Role: {role}")


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
@pytest.mark.parametrize("role", [None, "implementer"])
def test_the_probe_state_is_refused_in_an_order_session(
    session_root: Path, home: Path, path_dirs: list[Path], role: str | None
) -> None:
    _bundles(session_root)
    write_pass_and_order(session_root, ORDER_IMPLEMENTER, IMPLEMENT_NAME)
    env = {**ENV_RUN7_FIRED, **IMPLEMENT_FIRE}
    compose(env, session_root, home, path_dirs)
    before = _state(home)
    with pytest.raises(ProbeRefused, match="a waybill order started this session"):
        declare(role, env, session_root, home, path_dirs, probe=BRANCH)
    assert _state(home) == before


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
def test_an_environment_sets_no_probe_state(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _bundles(session_root)
    env = {**ENV_RUN5_UI, "REINSET_ROLE": "probe"}
    result = compose(env, session_root, home, path_dirs)
    assert result.role is None
    assert result.answers["resolved"]["probe"] is None
    assert any("'probe: <substrate branch>'" in error for error in result.errors)


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
@pytest.mark.parametrize("role", [None, "implementer"])
def test_a_probe_line_in_fired_data_is_refused(
    session_root: Path, home: Path, path_dirs: list[Path], role: str | None
) -> None:
    _bundles(session_root)
    compose(ENV_RUN7_FIRED, session_root, home, path_dirs)
    before = _state(home)
    with pytest.raises(ProbeRefused, match="fired data"):
        declare(
            role,
            ENV_RUN7_FIRED,
            session_root,
            home,
            path_dirs,
            probe=BRANCH,
            from_data=True,
        )
    assert _state(home) == before


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
@pytest.mark.parametrize("branch", ["", "  ", "two words"])
def test_a_probe_line_without_one_branch_is_refused(
    session_root: Path, home: Path, path_dirs: list[Path], branch: str
) -> None:
    _bundles(session_root)
    compose(ENV_RUN5_UI, session_root, home, path_dirs)
    before = _state(home)
    with pytest.raises(ProbeRefused, match="substrate branch"):
        declare("implementer", ENV_RUN5_UI, session_root, home, path_dirs, probe=branch)
    assert _state(home) == before


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
@pytest.mark.parametrize("role", DECLARABLE_ROLES)
def test_a_saved_probe_line_then_a_role_line_in_fired_data_set_both(
    session_root: Path, home: Path, path_dirs: list[Path], role: str
) -> None:
    _bundles(session_root)
    first = declare(None, ENV_RUN7_FIRED, session_root, home, path_dirs, probe=BRANCH)
    assert first.role is None
    assert first.answers["resolved"]["probe"] == BRANCH
    assert first.render_text.startswith(NO_ROLE_HEADING)
    result = declare(
        role, ENV_RUN7_FIRED, session_root, home, path_dirs, from_data=True
    )
    assert result.errors == []
    assert result.role == role
    assert result.answers["resolved"]["probe"] == BRANCH
    assert _gate(home)["probe"] == {"substrate_branch": BRANCH}


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
def test_a_role_line_in_fired_data_is_ignored_without_the_probe_state(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _bundles(session_root)
    compose(ENV_RUN7_FIRED, session_root, home, path_dirs)
    before = _state(home)
    with pytest.raises(RoleRefused, match=r"fired data.*outside the probe state"):
        declare(
            "implementer",
            ENV_RUN7_FIRED,
            session_root,
            home,
            path_dirs,
            from_data=True,
        )
    assert _state(home) == before


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
@pytest.mark.parametrize("role", DECLARABLE_ROLES)
def test_the_probe_state_quiets_the_handoff_hooks(
    session_root: Path, home: Path, path_dirs: list[Path], role: str
) -> None:
    # Both roles' profiles render the handing-off hooks without the state.
    _bundles(session_root)
    declare(role, ENV_RUN5_UI, session_root, home, path_dirs, probe=BRANCH)
    hooks = json.loads((home / ".claude" / "reinset" / "hooks.json").read_text())
    assert set(hooks) == {"gate"}


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
@pytest.mark.parametrize("role", DECLARABLE_ROLES)
def test_the_gate_data_carries_the_probe_state_and_the_substrate_branch(
    session_root: Path, home: Path, path_dirs: list[Path], role: str
) -> None:
    _bundles(session_root)
    result = declare(role, ENV_RUN5_UI, session_root, home, path_dirs, probe=BRANCH)
    gate = _gate(home)
    assert gate["role"] == role
    assert gate["probe"] == {"substrate_branch": BRANCH}
    assert result.answers["hooks"]["gate"] == gate


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
@pytest.mark.parametrize("role", DECLARABLE_ROLES)
def test_the_probe_state_closes_the_session_tools_of_a_worker(
    session_root: Path, home: Path, path_dirs: list[Path], role: str
) -> None:
    # The orchestrator closes nothing without the state.
    _bundles(session_root)
    declare(role, ENV_RUN5_UI, session_root, home, path_dirs, probe=BRANCH)
    closed = _gate(home)["closed_tools"]
    assert isinstance(closed, dict)
    for tool, group in WORKER_CLOSED_TOOLS.items():
        assert closed[tool] == group


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
@pytest.mark.parametrize("tool", GITHUB_WRITES)
@pytest.mark.parametrize("role", DECLARABLE_ROLES)
def test_the_probe_state_closes_every_github_write(
    session_root: Path, home: Path, path_dirs: list[Path], role: str, tool: str
) -> None:
    _bundles(session_root)
    declare(role, ENV_RUN5_UI, session_root, home, path_dirs, probe=BRANCH)
    closed = _gate(home)["closed_tools"]
    assert isinstance(closed, dict)
    assert closed[tool] == "write to GitHub"


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
@pytest.mark.parametrize("role", DECLARABLE_ROLES)
def test_a_push_to_the_substrate_branch_stays_open(
    session_root: Path, home: Path, path_dirs: list[Path], role: str
) -> None:
    # Decision 172: meta's tool gate lets a push to gate.probe.substrate_branch
    # through and closes every other push; the composer closes no shell.
    _bundles(session_root)
    declare(role, ENV_RUN5_UI, session_root, home, path_dirs, probe=BRANCH)
    gate = _gate(home)
    closed = gate["closed_tools"]
    assert isinstance(closed, dict)
    assert "Bash" not in closed
    for tool in GITHUB_READS:
        assert tool not in closed
    assert gate["probe"] == {"substrate_branch": BRANCH}


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
@pytest.mark.parametrize("role", DECLARABLE_ROLES)
def test_the_probe_state_survives_a_compaction(
    session_root: Path, home: Path, path_dirs: list[Path], role: str
) -> None:
    _bundles(session_root)
    declare(role, ENV_RUN5_UI, session_root, home, path_dirs, probe=BRANCH)
    before = _state(home)
    again = compose(ENV_RUN5_UI, session_root, home, path_dirs)
    assert again.role == role
    assert again.answers["resolved"]["probe"] == BRANCH
    assert _state(home) == before


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
def test_a_role_from_fired_data_survives_a_compaction_with_the_state(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _bundles(session_root)
    declare(None, ENV_RUN7_FIRED, session_root, home, path_dirs, probe=BRANCH)
    declare(
        "implementer", ENV_RUN7_FIRED, session_root, home, path_dirs, from_data=True
    )
    before = _state(home)
    again = compose(ENV_RUN7_FIRED, session_root, home, path_dirs)
    assert again.role == "implementer"
    assert again.answers["resolved"]["probe"] == BRANCH
    assert _state(home) == before


@pytest.mark.xfail(strict=True, reason="red: pandoscope#70")
@pytest.mark.parametrize("role", DECLARABLE_ROLES)
def test_the_instructions_differ_from_the_role_alone_by_one_line(
    session_root: Path, path_dirs: list[Path], tmp_path: Path, role: str
) -> None:
    _bundles(session_root)
    alone_home = tmp_path / "alone"
    probe_home = tmp_path / "probing"
    for home in (alone_home, probe_home):
        (home / ".claude").mkdir(parents=True)
    alone = declare(role, PRINCIPAL, session_root, alone_home, path_dirs)
    probing = declare(
        role, PRINCIPAL, session_root, probe_home, path_dirs, probe=BRANCH
    )
    alone_lines = alone.render_text.splitlines(keepends=True)
    probe_lines = probing.render_text.splitlines(keepends=True)
    extra = [line for line in probe_lines if line not in alone_lines]
    assert len(extra) == 1
    assert BRANCH in extra[0]
    assert PRIVACY_RULE in extra[0]
    probe_lines.remove(extra[0])
    assert "".join(probe_lines).encode() == alone.render_text.encode()
