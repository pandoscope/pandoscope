"""
``configpull.unchecked``: the gate on the checks of the config pull request (#77).

Every check and every status on the head counts; one of a name does not
hide another of that name (finding 3 of the mythos review of #86),
and one past the first page counts too (finding 1 of the second).
A check that ran again counts by its newest run (the second real run of #96).
The snapshot gate, the merge approval and the aggregate ``ci-ok`` are left out,
and every check suite on the head must have completed (rulings 9 and 10 of #96).
"""

from __future__ import annotations

import json

from pandoscope.org.configpull import (
    AGGREGATE,
    MERGE_APPROVAL,
    SNAPSHOT_GATE,
    ConfigPull,
    unchecked,
)

from .fakes import FakeRun

SHA = "c0" * 20
PULL = ConfigPull(
    "my-org/meta", "config-my-app", 1, "https://github.com/my-org/meta/pull/1", SHA
)
PAGED = ("gh", "api", "--paginate", "--slurp")
COMMIT = f"repos/my-org/meta/commits/{SHA}"
CHECK_RUNS = (*PAGED, f"{COMMIT}/check-runs?per_page=100")
STATUSES = (*PAGED, f"{COMMIT}/status?per_page=100")
SUITES = (*PAGED, f"{COMMIT}/check-suites?per_page=100")
# The combined status unpaginated: the forge's first page, 30 statuses.
STATUS = ("gh", "api", f"{COMMIT}/status")
ACTIONS = {"slug": "github-actions", "name": "GitHub Actions"}
WORKFLOW_RUNS = (*PAGED, f"repos/my-org/meta/actions/runs?head_sha={SHA}&per_page=100")


def checks(
    runs: list[tuple[str, str]],
    statuses: list[tuple[str, str]] | None = None,
    suites: list[tuple[int, str]] | None = None,
) -> FakeRun:
    """
    A forge whose head carries ``runs`` (name, conclusion) and ``statuses``.

    ``suites`` (id, status) are the head's check suites, each of GitHub Actions;
    by default one that has completed.
    """
    listed = [
        {"name": name, "status": "completed", "conclusion": conclusion}
        for name, conclusion in runs
    ]
    page = {"total_count": len(listed), "check_runs": listed}
    contexts = [
        {"context": context, "state": state} for context, state in statuses or []
    ]
    suited = [
        {"id": number, "status": status, "app": ACTIONS}
        for number, status in ([(1, "completed")] if suites is None else suites)
    ]
    return FakeRun(
        answers={
            CHECK_RUNS: json.dumps([page]),
            STATUSES: json.dumps(_pages(contexts, 100)),
            STATUS: json.dumps(_pages(contexts, 30)[0]),
            SUITES: json.dumps([{"total_count": len(suited), "check_suites": suited}]),
            WORKFLOW_RUNS: json.dumps([{"total_count": 0, "workflow_runs": []}]),
        }
    )


def _pages(contexts: list[dict[str, str]], size: int) -> list[dict[str, object]]:
    """The combined status as the forge pages it, ``size`` statuses a page."""
    chunks = [contexts[at : at + size] for at in range(0, len(contexts), size)]
    return [{"state": "pending", "statuses": chunk} for chunk in chunks or [[]]]


def test_a_failed_run_is_not_hidden_by_a_green_run_of_its_name() -> None:
    """Two suites, push and pull_request, each with a ``lint`` run."""
    run = checks([("lint", "failure"), ("lint", "success")])

    why, red = unchecked(PULL, SHA, run=run)

    assert red == ["lint (failure)"]
    assert why is not None
    assert "lint (failure)" in why


def test_a_failed_run_is_not_hidden_by_a_green_status_of_its_name() -> None:
    run = checks([("lint", "failure")], [("lint", "success")])

    why, red = unchecked(PULL, SHA, run=run)

    assert red == ["lint (failure)"]
    assert why is not None


def test_each_check_that_is_not_green_is_named() -> None:
    run = checks([("lint", "failure"), ("lint", "success")], [("lint", "pending")])

    _, red = unchecked(PULL, SHA, run=run)

    assert red == ["lint (failure)", "lint (pending)"]


def test_every_check_green_lets_apply_write() -> None:
    run = checks([("lint", "success"), ("lint", "success")], [("tests", "success")])

    assert unchecked(PULL, SHA, run=run) == (None, [])


def test_a_failed_status_on_the_second_page_counts() -> None:
    """31 statuses: 30 green, then one failed past the forge's first page."""
    green = [(f"lint-{at}", "success") for at in range(30)]
    run = checks([("tests", "success")], [*green, ("deploy", "failure")])

    why, red = unchecked(PULL, SHA, run=run)

    assert red == ["deploy (failure)"]
    assert why is not None
    assert "deploy (failure)" in why


def test_ci_ok_red_only_for_the_snapshot_and_the_approval_does_not_refuse() -> None:
    """Ruling 9 of #96: the aggregate is red while the checks left out are."""
    left_out = [(SNAPSHOT_GATE, "failure"), (MERGE_APPROVAL, "failure")]
    run = checks([("lint", "success"), *left_out, (AGGREGATE, "failure")])

    assert unchecked(PULL, SHA, run=run) == (None, [])


def test_a_status_named_as_a_check_left_out_is_left_out_too() -> None:
    run = checks([("lint", "success")], [(AGGREGATE, "failure")])

    assert unchecked(PULL, SHA, run=run) == (None, [])


def test_another_red_check_refuses_beside_a_red_ci_ok() -> None:
    run = checks([("lint", "failure"), (AGGREGATE, "failure")])

    why, red = unchecked(PULL, SHA, run=run)

    assert red == ["lint (failure)"]
    assert why is not None
    assert AGGREGATE not in why.split(":", 1)[1]


def test_a_missing_merge_approval_does_not_refuse() -> None:
    """Ruling 10 of #96, approve last: the pull request is approved after apply."""
    run = checks([("lint", "success"), (MERGE_APPROVAL, "failure")])

    assert unchecked(PULL, SHA, run=run) == (None, [])


def test_a_check_suite_in_progress_refuses_and_is_named() -> None:
    """What ci-ok waited for: a workflow still running, its checks all green."""
    run = checks([("lint", "success")], suites=[(1, "completed"), (5, "in_progress")])

    why, red = unchecked(PULL, SHA, run=run)

    assert red == ["suite 5 of GitHub Actions (in_progress)"]
    assert why is not None
    assert "not every check suite" in why
    assert "suite 5 of GitHub Actions (in_progress)" in why
    assert "--force" in why


def test_a_queued_suite_without_checks_yet_refuses() -> None:
    """A workflow that has not started: its suite is there before any of its runs."""
    run = checks([("lint", "success")], suites=[(1, "completed"), (9, "queued")])

    _, red = unchecked(PULL, SHA, run=run)

    assert red == ["suite 9 of GitHub Actions (queued)"]


def test_a_suite_of_another_app_left_queued_does_not_refuse() -> None:
    """An installed app that never runs a check leaves its suite queued for good."""
    run = checks([("lint", "success")], suites=[(1, "completed")])
    idle = {"id": 3, "status": "queued", "app": {"slug": "claude", "name": "Claude"}}
    suites = json.loads(run.answers[SUITES])
    suites[0]["check_suites"].append(idle)
    run.answers[SUITES] = json.dumps(suites)

    assert unchecked(PULL, SHA, run=run) == (None, [])


def test_a_red_check_and_a_running_suite_are_both_named() -> None:
    run = checks([("lint", "failure")], suites=[(5, "in_progress")])

    why, red = unchecked(PULL, SHA, run=run)

    assert red == ["lint (failure)", "suite 5 of GitHub Actions (in_progress)"]
    assert why is not None
    assert "lint (failure)" in why
    assert "suite 5" in why


def test_a_head_without_any_check_is_refused_without_override() -> None:
    run = checks([], suites=[])

    why, red = unchecked(PULL, SHA, run=run)

    assert why is not None
    assert "no check ran" in why
    assert "--force" not in why
    assert red == []


def test_a_head_with_only_the_checks_left_out_is_refused() -> None:
    """Nothing apply counts has tested the config."""
    run = checks([(MERGE_APPROVAL, "success"), (AGGREGATE, "success")])

    why, red = unchecked(PULL, SHA, run=run)

    assert why is not None
    assert "no check ran" in why
    assert red == []


def test_no_check_yet_while_a_suite_runs_says_to_wait_for_it() -> None:
    run = checks([], suites=[(9, "queued")])

    why, red = unchecked(PULL, SHA, run=run)

    assert why is not None
    assert "wait for suite 9 of GitHub Actions (queued)" in why
    assert red == []


def ran(
    name: str, conclusion: str, number: int, suite: int, app: dict[str, str] = ACTIONS
) -> dict[str, object]:
    """A completed check run as the forge lists it: its id, app and check suite."""
    return {
        "id": number,
        "name": name,
        "status": "completed",
        "conclusion": conclusion,
        "app": app,
        "check_suite": {"id": suite},
    }


def forge_with(
    runs: list[dict[str, object]], workflows: list[tuple[int, str, str]]
) -> FakeRun:
    """A head with ``runs``; ``workflows`` (suite, path, event) its workflow runs."""
    run = checks([])
    run.answers[CHECK_RUNS] = json.dumps(
        [{"total_count": len(runs), "check_runs": runs}]
    )
    listed = [
        {"check_suite_id": suite, "path": path, "event": event}
        for suite, path, event in workflows
    ]
    run.answers[WORKFLOW_RUNS] = json.dumps(
        [{"total_count": len(listed), "workflow_runs": listed}]
    )
    return run


TICKET = ".github/workflows/ticket.yml"


def test_a_check_that_failed_then_passed_after_an_edit_is_green() -> None:
    """The second real run of #96: the ticket check reran once the body named one."""
    run = forge_with(
        [
            ran("ticket reference", "failure", 11, 1),
            ran("ticket reference", "success", 12, 2),
        ],
        [(1, TICKET, "pull_request"), (2, TICKET, "pull_request")],
    )

    assert unchecked(PULL, SHA, run=run) == (None, [])


def test_a_rerun_in_the_same_suite_replaces_the_run_before_it() -> None:
    """A rerun of a failed job: a new attempt, its check run in the same suite."""
    run = forge_with(
        [ran("lint", "success", 31, 3), ran("lint", "failure", 30, 3)],
        [(3, ".github/workflows/lint.yml", "pull_request")],
    )

    assert unchecked(PULL, SHA, run=run) == (None, [])


def test_a_newer_failed_run_of_a_check_refuses() -> None:
    run = forge_with(
        [ran("lint", "success", 30, 3), ran("lint", "failure", 31, 4)],
        [
            (3, ".github/workflows/lint.yml", "pull_request"),
            (4, ".github/workflows/lint.yml", "pull_request"),
        ],
    )

    _, red = unchecked(PULL, SHA, run=run)

    assert red == ["lint (failure)"]


def test_a_failed_check_of_one_workflow_is_not_hidden_by_another_s_namesake() -> None:
    """Two workflows that name a check alike are two checks: each counts."""
    run = forge_with(
        [ran("tests", "failure", 21, 1), ran("tests", "success", 22, 2)],
        [
            (1, ".github/workflows/unit.yml", "pull_request"),
            (2, ".github/workflows/e2e.yml", "pull_request"),
        ],
    )

    why, red = unchecked(PULL, SHA, run=run)

    assert red == ["tests (failure)"]
    assert why is not None


def test_one_workflow_s_check_on_push_and_on_pull_request_are_two_checks() -> None:
    """The push run and the pull_request run of one workflow test different trees."""
    lint = ".github/workflows/lint.yml"
    run = forge_with(
        [ran("lint", "failure", 21, 1), ran("lint", "success", 22, 2)],
        [(1, lint, "push"), (2, lint, "pull_request")],
    )

    _, red = unchecked(PULL, SHA, run=run)

    assert red == ["lint (failure)"]


def test_another_app_s_check_of_the_same_name_counts_too() -> None:
    other = {"slug": "my-ci", "name": "My CI"}
    run = forge_with(
        [ran("lint", "failure", 21, 1, other), ran("lint", "success", 22, 2)],
        [(2, ".github/workflows/lint.yml", "pull_request")],
    )

    _, red = unchecked(PULL, SHA, run=run)

    assert red == ["lint (failure)"]


def test_a_suite_no_workflow_run_names_is_a_check_of_its_own() -> None:
    run = forge_with(
        [ran("lint", "failure", 21, 1), ran("lint", "success", 22, 2)],
        [(2, ".github/workflows/lint.yml", "pull_request")],
    )

    _, red = unchecked(PULL, SHA, run=run)

    assert red == ["lint (failure)"]


def test_the_workflow_runs_are_read_only_when_two_runs_share_a_name() -> None:
    run = checks([("lint", "success"), ("tests", "success")])

    assert unchecked(PULL, SHA, run=run) == (None, [])
    assert not any("actions/runs" in " ".join(cmd) for cmd, _ in run.calls)


def test_without_an_override_the_reason_names_no_force() -> None:
    """``apply org`` has no --force (ruling 10 of #96); ``apply repo`` keeps it."""
    run = checks([("lint", "failure")], suites=[(5, "in_progress")])

    why, red = unchecked(PULL, SHA, run=run, override=False)

    assert why is not None
    assert "--force" not in why
    assert why.endswith("apply writes to live only once they are")
    assert red == ["lint (failure)", "suite 5 of GitHub Actions (in_progress)"]
