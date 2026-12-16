"""The composed orchestrator carries the rules of pandoscope#176."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.reinset.compose import declare

from .test_compose import PRINCIPAL, _bundles

# pandoscope#176: the principal's rules of 2026-12-16, in the words a test can find.
DEAD_ORDER_RULE = [
    "You may close an order's pull request in the waybill",
    "when the order is placed again or its worker died,",
    "and you tell the principal in the same reply",
]
FAILURE_RULE = [
    "On every failure you meet, be it a stuck or dead worker,",
    "a red check, or a tool or hook that refuses,",
    "you check whether a ticket records it, and file one if none does.",
    "You record the detection in the evidence store, evidence-memory,",
    "where the session has no clone of it,",
    "the ticket alone suffices.",
    "When the same failure happened before, you tell the principal,",
]


@pytest.mark.xfail(strict=True)
def test_the_orchestrator_claude_md_carries_the_rules_on_dead_orders_and_failures(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _bundles(session_root)
    result = declare("orchestrator", PRINCIPAL, session_root, home, path_dirs)
    assert result.errors == []
    # The prose breaks its lines at clauses; the words are what must match.
    on_disk = " ".join(result.render_path.read_text().split())
    for phrase in DEAD_ORDER_RULE + FAILURE_RULE:
        assert phrase in on_disk, phrase
