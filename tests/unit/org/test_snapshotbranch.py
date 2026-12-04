"""The branch of a snapshot pull request of its own (finding 7 of the trial of #86)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pandoscope.org.snapshotbranch import snapshot_branch

AT = "2026-11-30T12:00:00Z"
PATTERN = r"claude/((?:[a-z][a-z0-9]*?)?\d+(?:-(?:[a-z][a-z0-9]*?)?\d+)*)-"


def keywords(meta: Path, pattern: str) -> None:
    path = meta / ".github" / "reference-keywords.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"branch_pattern": pattern}))


def test_without_the_keywords_file_the_name_is_plain(tmp_path: Path) -> None:
    assert snapshot_branch(tmp_path, "lean", AT) == "snapshot-lean-20261130T1200Z"


def test_the_agent_branch_shape_leaves_the_ticket_to_fill(tmp_path: Path) -> None:
    keywords(tmp_path, PATTERN)
    branch = snapshot_branch(tmp_path, "lean", AT)
    assert branch == "claude/<ticket>-snapshot-lean-20261130T1200Z"


def test_a_pattern_the_plain_name_matches_keeps_it(tmp_path: Path) -> None:
    keywords(tmp_path, r"snapshot-")
    assert snapshot_branch(tmp_path, "lean", AT) == "snapshot-lean-20261130T1200Z"


def test_a_pattern_neither_name_matches_is_refused_naming_it(tmp_path: Path) -> None:
    keywords(tmp_path, r"release/")
    with pytest.raises(ValueError, match="release/"):
        snapshot_branch(tmp_path, "lean", AT)
