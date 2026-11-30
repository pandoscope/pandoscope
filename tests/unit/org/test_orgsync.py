"""`org sync`: each entry's steps, the org-wide reconcile, then the checks (#71)."""

from __future__ import annotations

from pandoscope.org.orgsync import OrgResult, sync_org
from pandoscope.org.plan import Repo
from pandoscope.org.reconcile import Outcome
from pandoscope.org.reposync import StepReport

PLAN = [
    Repo("meta", "Org docs.", {"agentic_subtemplate": "template"}),
    Repo("app", "The app.", {"agentic_subtemplate": "template"}),
]


class Recorder:
    """Stands in for the per-repo steps, the reconcile and the check; records order."""

    def __init__(self, exists: str = "exists") -> None:
        self.events: list[str] = []
        self.exists = exists

    def sync(self, repo: Repo) -> list[StepReport]:
        self.events.append(f"sync {repo.name}")
        return [StepReport("exists", self.exists)]

    def reconcile(self, org: str, plan: list[Repo]) -> list[Outcome]:
        self.events.append(f"reconcile {org} {[repo.name for repo in plan]}")
        return [Outcome("settings", 0, [])]

    def check(self, repo: Repo) -> StepReport:
        self.events.append(f"check {repo.name}")
        return StepReport("check", "OK", [f"OK {repo.name}"])


def test_sync_runs_repo_steps_per_entry_then_the_reconcile_then_the_checks() -> None:
    recorder = Recorder()
    result = sync_org(
        "o",
        PLAN,
        sync_repo=recorder.sync,
        reconcile=recorder.reconcile,
        check=recorder.check,
    )
    assert recorder.events == [
        "sync meta",
        "sync app",
        "reconcile o ['meta', 'app']",
        "check meta",
        "check app",
    ]
    assert result == OrgResult(
        {
            "meta": [StepReport("exists", "exists")],
            "app": [StepReport("exists", "exists")],
        },
        [Outcome("settings", 0, [])],
        {
            "meta": StepReport("check", "OK", ["OK meta"]),
            "app": StepReport("check", "OK", ["OK app"]),
        },
    )


def test_a_dry_run_checks_no_repo_it_found_absent() -> None:
    recorder = Recorder(exists="would create")
    result = sync_org(
        "o",
        PLAN,
        sync_repo=recorder.sync,
        reconcile=recorder.reconcile,
        check=recorder.check,
    )
    assert not any(event.startswith("check") for event in recorder.events)
    assert result.checks["app"] == StepReport(
        "check", "skipped", ["the repo does not exist yet"]
    )


def test_without_a_check_there_are_no_checks() -> None:
    recorder = Recorder()
    result = sync_org("o", PLAN, sync_repo=recorder.sync, reconcile=recorder.reconcile)
    assert result.checks == {}
    assert recorder.events[-1] == "reconcile o ['meta', 'app']"


def test_a_repo_whose_sync_failed_stops_the_run_before_the_reconcile() -> None:
    """The reconcile would protect the main that the failed stamp has yet to push to."""
    recorder = Recorder()

    def sync(repo: Repo) -> list[StepReport]:
        recorder.events.append(f"sync {repo.name}")
        return [StepReport("exists", "created"), StepReport("first commit", "FAILED")]

    result = sync_org(
        "o", PLAN, sync_repo=sync, reconcile=recorder.reconcile, check=recorder.check
    )
    assert recorder.events == ["sync meta"]
    assert list(result.repos) == ["meta"]
    assert result.outcomes == []


def test_a_reconcile_that_fails_is_reported_and_nothing_is_checked() -> None:
    recorder = Recorder()

    def reconcile(org: str, plan: list[Repo]) -> list[Outcome]:
        msg = "sync-gh-repo-rulesets.sh for org='o' failed (exit 2): bad conf"
        raise RuntimeError(msg)

    result = sync_org(
        "o", PLAN, sync_repo=recorder.sync, reconcile=reconcile, check=recorder.check
    )
    failure = "sync-gh-repo-rulesets.sh for org='o' failed (exit 2): bad conf"
    assert result.failed == StepReport("reconcile", "FAILED", [failure])
    assert not any(event.startswith("check") for event in recorder.events)


def test_a_dry_run_reports_a_repo_it_found_absent_as_reconciled_once_created() -> None:
    """The org's reconcilers filter the live listing, so an absent repo is not in it."""
    recorder = Recorder(exists="would create")
    result = sync_org("o", PLAN, sync_repo=recorder.sync, reconcile=recorder.reconcile)

    assert result.repos["app"][-1] == StepReport(
        "reconcile", "would reconcile", ["the repo does not exist yet"]
    )
    assert recorder.events.count("reconcile o ['meta', 'app']") == 1
