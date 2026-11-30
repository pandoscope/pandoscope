"""The snapshot: what the forge holds of a repository, written to git (#77)."""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import yaml

from pandoscope.org import snapshot

from .forgefake import FakeForge, LiveRepo


def forge_with_lean() -> FakeForge:
    forge = FakeForge()
    forge.repos["lean"] = LiveRepo(
        "lean",
        private=True,
        description="A trial project.",
        branches=["main"],
        variables={"LABELS_SYNC_ENABLED": "true"},
        secrets={"LABELS_TOKEN": "2026-11-30T12:00:00Z"},
        collaborators={"principal": "admin"},
    )
    return forge


def test_a_repo_the_caller_does_not_see_is_absent_and_nothing_else() -> None:
    assert snapshot.take("o", "lean", FakeForge()) == {"present": False}


def test_the_snapshot_holds_what_can_be_configured() -> None:
    taken = snapshot.take("o", "lean", forge_with_lean())

    assert taken["present"] is True
    assert taken["settings"]["visibility"] == "private"
    assert taken["settings"]["default_branch"] == "main"
    assert taken["settings"]["has_wiki"] is True
    assert taken["variables"] == {"LABELS_SYNC_ENABLED": "true"}
    assert taken["collaborators"] == {"principal": "admin"}
    assert taken["environments"] == {}
    assert taken["webhooks"] == []
    assert taken["actions_permissions"] == {"enabled": True, "allowed_actions": "all"}


def test_fields_that_cannot_be_configured_stay_out_and_are_named() -> None:
    taken = snapshot.take("o", "lean", forge_with_lean())

    assert "pushed_at" not in taken["settings"]
    assert "stargazers_count" not in taken["settings"]
    assert {"pushed_at", "stargazers_count", "size", "id"} <= set(taken["excluded"])


def test_a_secret_is_its_update_time_never_its_value() -> None:
    taken = snapshot.take("o", "lean", forge_with_lean())
    assert taken["secrets"] == {"LABELS_TOKEN": {"updated_at": "2026-11-30T12:00:00Z"}}


def test_a_section_the_plan_refuses_is_unreadable_with_the_reason() -> None:
    taken = snapshot.take("o", "lean", forge_with_lean())
    assert "Upgrade to GitHub Pro" in taken["rulesets"]["unreadable"]


def test_a_snapshot_is_written_and_read_back(tmp_path: Path) -> None:
    observed = snapshot.take("o", "lean", forge_with_lean())
    taken = {"by": "apply", "config": "c" * 40, "at": "t", "steps": ["exists created"]}

    path = snapshot.write(tmp_path, "lean", observed, taken)

    assert path == tmp_path / "snapshot" / "lean.yml"
    data = yaml.safe_load(path.read_text())
    assert data["taken"] == taken
    assert snapshot.read(tmp_path, "lean") == data
    assert snapshot.read(tmp_path, "other") is None


def test_differences_name_each_changed_value() -> None:
    before = snapshot.take("o", "lean", forge_with_lean())
    forge = forge_with_lean()
    forge.repos["lean"].variables["LABELS_SYNC_ENABLED"] = "false"
    forge.repos["lean"].variables["EXTRA"] = "1"
    after = snapshot.take("o", "lean", forge)

    found = snapshot.differences(before, after)

    assert (
        snapshot.Difference("variables", "LABELS_SYNC_ENABLED", "true", "false")
        in found
    )
    assert snapshot.Difference("variables", "EXTRA", None, "1") in found
    assert len(found) == 2


def test_a_repo_absent_from_the_snapshot_differs_in_its_presence() -> None:
    after = snapshot.take("o", "lean", forge_with_lean())
    found = snapshot.differences(None, after)
    assert found == [snapshot.Difference("present", "present", False, True)]


def test_the_way_a_snapshot_was_taken_is_no_difference() -> None:
    observed = snapshot.take("o", "lean", forge_with_lean())
    before = {**observed, "taken": {"by": "apply"}, "excluded": ["x"]}
    assert snapshot.differences(before, observed) == []


def unindented_sequences(text: str) -> list[str]:
    """
    Return each line where a block sequence starts no deeper than its key.

    The equivalent of yamllint's default indentation rule (indent-sequences: true)
    as the config repository's lint runs it: "wrong indentation: expected 2 but
    found 0" for a list under a key.
    """
    found = []
    lines = [line for line in text.splitlines() if line.strip() and line[0] != "#"]
    for before, line in pairwise(lines):
        if not (line.lstrip().startswith("- ") and before.rstrip().endswith(":")):
            continue
        key = len(before) - len(before.lstrip(" -"))
        if len(line) - len(line.lstrip()) <= key:
            found.append(line)
    return found


def test_a_written_snapshot_indents_its_lists_as_the_config_s_lint_wants(
    tmp_path: Path,
) -> None:
    """Finding 8 of the trial of #86: 'wrong indentation: expected 2 but found 0'."""
    observed = snapshot.take("o", "lean", forge_with_lean())
    taken = {"by": "apply", "config": "c" * 40, "at": "t", "steps": ["exists created"]}

    path = snapshot.write(tmp_path, "lean", observed, taken)

    text = path.read_text()
    assert "\n  steps:\n    - exists created\n" in text
    assert unindented_sequences(text) == []
    assert yaml.safe_load(text) == {"taken": taken, **observed}
