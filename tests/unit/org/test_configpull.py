"""
``configpull.unchecked``: the gate on the checks of the config pull request (#77).

Every check run and every status on the head counts; one of a name does not
hide another of that name (finding 3 of the mythos review of #86),
and one past the first page counts too (finding 1 of the second).
"""

from __future__ import annotations

import json

from pandoscope.org.configpull import ConfigPull, unchecked

from .fakes import FakeRun

SHA = "c0" * 20
PULL = ConfigPull("o/meta", "config-lean", 1, "https://github.com/o/meta/pull/1", SHA)
PAGED = ("gh", "api", "--paginate", "--slurp")
CHECK_RUNS = (*PAGED, f"repos/o/meta/commits/{SHA}/check-runs?per_page=100")
STATUSES = (*PAGED, f"repos/o/meta/commits/{SHA}/status?per_page=100")
# The combined status unpaginated: the forge's first page, 30 statuses.
STATUS = ("gh", "api", f"repos/o/meta/commits/{SHA}/status")


def checks(
    runs: list[tuple[str, str]], statuses: list[tuple[str, str]] | None = None
) -> FakeRun:
    """A forge whose head carries ``runs`` (name, conclusion) and ``statuses``."""
    listed = [
        {"name": name, "status": "completed", "conclusion": conclusion}
        for name, conclusion in runs
    ]
    page = {"total_count": len(listed), "check_runs": listed}
    contexts = [
        {"context": context, "state": state} for context, state in statuses or []
    ]
    return FakeRun(
        answers={
            CHECK_RUNS: json.dumps([page]),
            STATUSES: json.dumps(_pages(contexts, 100)),
            STATUS: json.dumps(_pages(contexts, 30)[0]),
        }
    )


def _pages(contexts: list[dict[str, str]], size: int) -> list[dict[str, object]]:
    """The combined status as the forge pages it, ``size`` statuses a page."""
    chunks = [contexts[at : at + size] for at in range(0, len(contexts), size)]
    return [{"state": "pending", "statuses": chunk} for chunk in chunks or [[]]]


def test_a_failed_run_is_not_hidden_by_a_green_run_of_its_name() -> None:
    """Two suites, push and pull_request, each with a ``ci-ok`` run."""
    run = checks([("ci-ok", "failure"), ("ci-ok", "success")])

    why, red = unchecked(PULL, SHA, run=run)

    assert red == ["ci-ok (failure)"]
    assert why is not None
    assert "ci-ok (failure)" in why


def test_a_failed_run_is_not_hidden_by_a_green_status_of_its_name() -> None:
    run = checks([("ci-ok", "failure")], [("ci-ok", "success")])

    why, red = unchecked(PULL, SHA, run=run)

    assert red == ["ci-ok (failure)"]
    assert why is not None


def test_each_check_that_is_not_green_is_named() -> None:
    run = checks([("ci-ok", "failure"), ("ci-ok", "success")], [("ci-ok", "pending")])

    _, red = unchecked(PULL, SHA, run=run)

    assert red == ["ci-ok (failure)", "ci-ok (pending)"]


def test_every_check_green_lets_apply_write() -> None:
    run = checks([("ci-ok", "success"), ("ci-ok", "success")], [("lint", "success")])

    assert unchecked(PULL, SHA, run=run) == (None, [])


def test_a_failed_status_on_the_second_page_counts() -> None:
    """31 statuses: 30 green, then one failed past the forge's first page."""
    green = [(f"lint-{at}", "success") for at in range(30)]
    run = checks([("ci-ok", "success")], [*green, ("deploy", "failure")])

    why, red = unchecked(PULL, SHA, run=run)

    assert red == ["deploy (failure)"]
    assert why is not None
    assert "deploy (failure)" in why
