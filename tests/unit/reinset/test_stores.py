"""The stores a role requires and the stores it can work without (meta#209)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.reinset.profiles import Profile
from pandoscope.reinset.stores import StoreError, missing_required, role_stores

URL = "https://forge.example.test/org/session-memory.git"


def _profile(data: dict[str, object]) -> Profile:
    return Profile("orchestrator", "pandoscope", Path("orchestrator.yml"), data)


def test_role_stores_reads_both_lists() -> None:
    profile = _profile(
        {"stores": {"required": ["session-memory"], "optional": ["decision-memory"]}}
    )
    assert role_stores(profile) == (["session-memory"], ["decision-memory"])


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        ({}, "lists no stores"),
        ({"stores": ["session-memory"]}, "lists no stores"),
        ({"stores": {"required": []}}, "optional"),
        ({"stores": {"required": "session-memory", "optional": []}}, "required"),
        ({"stores": {"required": ["wiki"], "optional": []}}, "unknown store 'wiki'"),
    ],
)
def test_a_profile_off_the_stores_schema_is_refused(
    data: dict[str, object], reason: str
) -> None:
    with pytest.raises(StoreError, match=reason):
        role_stores(_profile(data))


def test_a_required_store_with_a_clone_is_not_missing(session_root: Path) -> None:
    profile = _profile({"stores": {"required": ["session-memory"], "optional": []}})
    env = {"SESSION_MEMORY_URL": URL}
    assert missing_required(profile, env, session_root) == []


def test_a_required_store_without_a_clone_is_named(tmp_path: Path) -> None:
    profile = _profile({"stores": {"required": ["session-memory"], "optional": []}})
    env = {"SESSION_MEMORY_URL": URL}
    (reason,) = missing_required(profile, env, tmp_path)
    assert "orchestrator requires the store session-memory" in reason
    assert str(tmp_path / "session-memory") in reason
    # A store URL is a secret: the reason names the variable, never its value.
    assert URL not in reason


def test_a_required_store_without_its_variable_is_named(session_root: Path) -> None:
    profile = _profile({"stores": {"required": ["session-memory"], "optional": []}})
    (reason,) = missing_required(profile, {}, session_root)
    assert "orchestrator requires the store session-memory" in reason
    assert "SESSION_MEMORY_URL is not set" in reason


def test_a_missing_optional_store_is_not_refused(tmp_path: Path) -> None:
    profile = _profile({"stores": {"required": [], "optional": ["session-memory"]}})
    assert missing_required(profile, {"SESSION_MEMORY_URL": URL}, tmp_path) == []
