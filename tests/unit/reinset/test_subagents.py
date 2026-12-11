"""The subagent types of a role (pandoscope#139)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from pandoscope.reinset.compose import Composition, compose, declare
from pandoscope.reinset.profiles import load_profile
from pandoscope.reinset.role import WORKER_CLOSED_TOOLS
from pandoscope.reinset.subagents import (
    MARKER,
    SHIPPED,
    SUBAGENT_TOOLS,
    SubagentError,
    definition,
)

from .conftest import ENV_RUN5_UI
from .test_compose import PRINCIPAL, _bundles

# S1Q6: restrictive first, loosen on friction.
# Only the orchestrator starts subagents.
EXPECTED_SUBAGENTS = {
    "implementer": [],
    "orchestrator": ["scratch-builder"],
    "probe": [],
    "reviewer": [],
}


def _agents(home: Path) -> Path:
    return home / ".claude" / "agents"


def _frontmatter_text(text: str) -> tuple[dict[str, object], str]:
    _, head, body = text.split("---\n", 2)
    data = yaml.safe_load(head)
    assert isinstance(data, dict)
    return data, body


def _frontmatter(path: Path) -> tuple[dict[str, object], str]:
    """Return the frontmatter mapping and the body of an agent definition."""
    return _frontmatter_text(path.read_text())


def _compose_role(
    role: str, session_root: Path, home: Path, path_dirs: list[Path]
) -> Composition:
    """Compose ``role`` from the source that may set it."""
    _bundles(session_root)
    if role == "orchestrator":
        return declare(role, PRINCIPAL, session_root, home, path_dirs)
    if role == "probe":
        return declare(role, ENV_RUN5_UI, session_root, home, path_dirs)
    env = {**ENV_RUN5_UI, "REINSET_ROLE": role}
    return compose(env, session_root, home, path_dirs)


@pytest.mark.parametrize("role", sorted(EXPECTED_SUBAGENTS))
def test_every_profile_renders_its_subagent_list_into_the_gate_data(
    role: str, session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    result = _compose_role(role, session_root, home, path_dirs)
    assert result.errors == []
    listed = load_profile(role, session_root).data["subagents"]
    assert listed == EXPECTED_SUBAGENTS[role]
    on_disk = json.loads(result.hooks_path.read_text())
    assert on_disk["gate"]["subagents"] == listed
    assert result.answers["subagents"] == listed


def test_a_composed_orchestrator_offers_a_type_without_connector_tools(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    result = _compose_role("orchestrator", session_root, home, path_dirs)
    assert result.errors == []
    path = _agents(home) / "scratch-builder.md"
    data, body = _frontmatter(path)
    assert data["name"] == "scratch-builder"
    assert data["description"]
    tools = [tool.strip() for tool in str(data["tools"]).split(",")]
    assert tools == list(SUBAGENT_TOOLS)
    assert not [tool for tool in tools if tool.startswith("mcp__")]
    assert not set(tools) & set(WORKER_CLOSED_TOOLS)
    assert "Agent" not in tools
    assert "never merged" in body


def test_a_worker_role_writes_no_agent_definition(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _compose_role("implementer", session_root, home, path_dirs)
    assert not list(_agents(home).glob("*.md"))


def test_a_role_without_the_type_removes_what_an_earlier_role_wrote(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _compose_role("orchestrator", session_root, home, path_dirs)
    stranger = _agents(home) / "stranger.md"
    stranger.write_text("---\nname: stranger\n---\nmine\n")
    result = declare("implementer", PRINCIPAL, session_root, home, path_dirs)
    assert result.errors == []
    assert not (_agents(home) / "scratch-builder.md").exists()
    assert stranger.read_text() == "---\nname: stranger\n---\nmine\n"


def test_a_session_without_a_role_removes_the_types_and_keeps_strangers(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _compose_role("orchestrator", session_root, home, path_dirs)
    stranger = _agents(home) / "stranger.md"
    stranger.write_text("mine\n")
    # Another session id, so the declared orchestrator does not carry over.
    env = {**ENV_RUN5_UI, "CLAUDE_CODE_SESSION_ID": "sess-other-0002"}
    result = compose(env, session_root, home, path_dirs)
    assert result.role is None
    assert not (_agents(home) / "scratch-builder.md").exists()
    assert stranger.read_text() == "mine\n"


def test_an_unmanaged_file_of_the_type_is_refused_and_left_alone(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _agents(home).mkdir(parents=True)
    mine = _agents(home) / "scratch-builder.md"
    mine.write_text("---\nname: scratch-builder\n---\nmine\n")
    result = _compose_role("orchestrator", session_root, home, path_dirs)
    assert result.role is None
    assert any(str(mine) in error for error in result.errors)
    assert mine.read_text() == "---\nname: scratch-builder\n---\nmine\n"


def _override(session_root: Path, role: str, text: str) -> None:
    path = session_root / "meta" / "reinset" / "profiles" / f"{role}.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


STORES = "stores: {required: [], optional: []}\n"


def test_a_profile_without_a_subagent_list_is_a_composer_error(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _override(session_root, "probe", f"role: probe\nskills: []\n{STORES}")
    result = declare("probe", ENV_RUN5_UI, session_root, home, path_dirs)
    assert result.role is None
    assert any("lists no subagents" in error for error in result.errors)
    assert not result.hooks_path.exists()


def test_a_profile_naming_an_unknown_type_is_a_composer_error(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _override(
        session_root,
        "probe",
        f"role: probe\nskills: []\n{STORES}subagents: [general-purpose]\n",
    )
    result = declare("probe", ENV_RUN5_UI, session_root, home, path_dirs)
    assert result.role is None
    (error,) = result.errors
    assert "'general-purpose'" in error
    assert "scratch-builder" in error


def test_another_harness_writes_no_agent_definition(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _override(
        session_root,
        "probe",
        f"role: probe\nskills: []\n{STORES}subagents: [scratch-builder]\n",
    )
    env = {"CLAUDE_CODE_SESSION_ID": "sess-other-0001"}
    result = declare("probe", env, session_root, home, path_dirs)
    assert result.answers["resolved"]["harness"] != "claude-code"
    assert result.role is None
    assert any("harness" in error for error in result.errors)
    assert not _agents(home).exists()


@pytest.mark.parametrize("path", sorted(SHIPPED.glob("*.yml")), ids=lambda p: p.stem)
def test_every_shipped_type_renders_a_marked_definition(path: Path) -> None:
    text = definition(path.stem)
    assert text.startswith(f"---\n{MARKER}\n")
    data, body = _frontmatter_text(text)
    assert data["name"] == path.stem
    assert data["tools"] == ", ".join(SUBAGENT_TOOLS)
    assert data["model"] == "inherit"
    assert body.strip()


def test_a_type_without_a_source_raises() -> None:
    with pytest.raises(SubagentError, match="no-such-type"):
        definition("no-such-type")


@pytest.mark.parametrize("missing", ["description", "prompt"])
def test_a_type_without_a_description_or_prompt_raises(
    missing: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fields = {"description": "d", "prompt": "p"}
    del fields[missing]
    (tmp_path / "bare.yml").write_text(yaml.safe_dump(fields))
    monkeypatch.setattr("pandoscope.reinset.subagents.SHIPPED", tmp_path)
    with pytest.raises(SubagentError, match=f"has no {missing}"):
        definition("bare")


# pandoscope#148: a type's description instructs and claims no enforcement.
# The type keeps Bash, and no gate stops a push inside it (pandoscope/meta#251).
SCRATCH_BUILDER_DESCRIPTION = (
    "Builds code that is never merged: a probe, an experiment, an example "
    "or a one-off script. It reads, writes and runs files in the session's "
    "clones. It must not push, post or reach another session."
)
ENFORCEMENT_CLAIMS = ("cannot", "is denied", "is blocked", "is prevented")


@pytest.mark.xfail(strict=True, reason="red: pandoscope#148")
def test_the_rendered_scratch_builder_carries_the_instructing_description() -> None:
    data, _ = _frontmatter_text(definition("scratch-builder"))
    assert data["description"] == SCRATCH_BUILDER_DESCRIPTION


@pytest.mark.xfail(strict=True, reason="red: pandoscope#148")
@pytest.mark.parametrize("path", sorted(SHIPPED.glob("*.yml")), ids=lambda p: p.stem)
def test_no_shipped_type_description_claims_an_enforcement(path: Path) -> None:
    data, _ = _frontmatter_text(definition(path.stem))
    description = str(data["description"]).lower()
    assert [claim for claim in ENFORCEMENT_CLAIMS if claim in description] == []
