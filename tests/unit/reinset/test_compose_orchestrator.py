"""The composed orchestrator carries the rules of pandoscope#176."""

from __future__ import annotations

from pathlib import Path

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
# pandoscope#176, extended on 2026-12-16: "Yes, extend both to all orchestrators".
STANDING_PERMISSIONS = [
    "You place the spec-fidelity review when a build returns with green checks,",
    "and a rebase order when a merge makes an open sibling pull request conflict.",
    "Failures of the checks `merge approval` and `ci-ok`",
    "before the principal's approval are expected.",
    "The principal keeps every ruling on a review finding,",
    "every marked decision, and all approvals and merges.",
]
WATCH_RULES = [
    "When you place an order, review orders included,",
    "you subscribe to its pull request in the waybill",
    "and to the pull request the order works on.",
    "About a minute after placing an order,",
    "you check that the worker's start record is on the order branch.",
    "On every wake you check the session state of each running worker,",
    "not only its commits.",
    "The Forge Budget rule of no subscriptions and no self check-ins",
    "does not apply to the orders you placed.",
    "These watch rules stand until pandoscope#171",
    "and pandoscope/agentic-engineering-template#409 make them unneeded.",
]


def test_the_orchestrator_claude_md_carries_the_rules_permissions_and_watch_rules(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _bundles(session_root)
    result = declare("orchestrator", PRINCIPAL, session_root, home, path_dirs)
    assert result.errors == []
    # The prose breaks its lines at clauses; the words are what must match.
    on_disk = " ".join(result.render_path.read_text().split())
    for phrase in DEAD_ORDER_RULE + FAILURE_RULE + STANDING_PERMISSIONS + WATCH_RULES:
        assert phrase in on_disk, phrase
