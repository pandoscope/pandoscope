"""
What every reconciler covers: the narrowing, the org's listing, the private check.

Each case runs every reconciler with nothing declared, so whatever it reports
comes from what it covers. Ported from the reconcilers' bats suites, where each
script carried its own copy of these cases.
"""

from __future__ import annotations

import pytest

from pandoscope.org.syncreport import NOT_VERIFIED, Report
from pandoscope.org.syncscope import Listed, private_check

from .synchelp import SYNCS, Sync, conf, context, forge_of, log, text

EVERY = pytest.mark.parametrize("sync", SYNCS.values(), ids=SYNCS.keys())


@EVERY
@pytest.mark.parametrize("narrowed", ["webapp", "every"])
def test_a_narrowing_that_is_no_scope_is_refused_before_anything_is_read(
    sync: Sync, narrowed: str
) -> None:
    forge = forge_of()
    result = sync(conf(), context(forge, narrowed=narrowed), True)
    assert result.code == 2
    assert result.lines[-1] == (
        f"SYNC_REPOS='{narrowed}' is not a scope; use all, only:r1,r2 or except:r1,r2"
    )
    assert forge.calls == []


@EVERY
@pytest.mark.parametrize("narrowed", ["only:", "except:,"])
def test_a_narrowing_with_an_empty_list_is_refused_before_anything_is_read(
    sync: Sync, narrowed: str
) -> None:
    forge = forge_of()
    result = sync(conf(), context(forge, narrowed=narrowed), True)
    assert result.code == 2
    assert f"SYNC_REPOS='{narrowed}' names no repo" in text(result)
    assert forge.calls == []


@EVERY
def test_an_only_scope_naming_a_repo_the_listing_lacks_is_manual_not_converged(
    sync: Sync,
) -> None:
    forge = forge_of()
    result = sync(conf(), context(forge, narrowed="only:webap"), True)
    assert result.code == 1
    assert (
        "MANUAL  webap: named by SYNC_REPOS but not in the org's repo listing"
        in text(result)
    )
    assert "Converged" not in text(result)
    assert log(forge) == ""


@EVERY
def test_an_only_scope_in_the_wrong_case_is_manual_and_names_the_listed_spelling(
    sync: Sync,
) -> None:
    result = sync(conf(), context(forge_of(), narrowed="only:WebApp"), True)
    assert result.code == 1
    assert "MANUAL  WebApp: named by SYNC_REPOS" in text(result)
    assert "the listing has 'webapp'; names match exactly" in text(result)
    assert "Converged" not in text(result)


@EVERY
def test_a_failed_repo_listing_exits_2_and_names_the_read_not_drift(sync: Sync) -> None:
    forge = forge_of()
    forge.refuse["orgs/o/repos"] = "Forbidden (HTTP 403)"
    result = sync(conf(), context(forge), True)
    assert result.code == 2
    assert result.lines[-1] == (
        "error: cannot read orgs/o/repos (the org's repo listing) with this token;"
        " nothing was checked"
    )
    assert "Drift remains" not in text(result)
    assert log(forge) == ""


@EVERY
def test_an_org_with_no_private_repo_declared_or_listed_converges_with_no_private_line(
    sync: Sync,
) -> None:
    forge = forge_of(("webapp", False, 101))
    result = sync(conf(), context(forge, private=()), True)
    assert result.code == 0
    assert "private" not in text(result)
    assert "Converged" in result.lines[-1]


@EVERY
def test_a_token_without_the_repo_scope_is_unread_for_the_private_repos_exit_3(
    sync: Sync,
) -> None:
    forge = forge_of(("webapp", False, 101))
    forge.scopes = ["read:org", "workflow"]
    result = sync(conf(), context(forge), True)
    assert result.code == 3
    unread = [line for line in result.lines if line.startswith("UNREAD")]
    assert unread == [
        "UNREAD  the private repositories (orgs/o/repos): gh's token lacks the repo"
        " scope (it holds: read:org, workflow), so the listing shows none of them."
        " Refresh it: gh auth refresh -s repo"
    ]
    assert "MANUAL" not in text(result)
    assert result.lines[-1] == NOT_VERIFIED
    assert log(forge) == ""


@EVERY
def test_a_token_with_the_repo_scope_missing_declared_private_repos_unread_for_each(
    sync: Sync,
) -> None:
    forge = forge_of(("webapp", False, 101))
    forge.scopes = ["read:org", "repo"]
    result = sync(conf(), context(forge, private=("vault", "ledger")), True)
    assert result.code == 3
    for name in ("vault", "ledger"):
        assert (
            f"UNREAD  {name} (orgs/o/repos): org.yml declares it private, and the org's"
            " repo listing lacks it. gh's token may not see it, or it is archived or"
            " not created yet"
        ) in result.lines
    assert "repo scope" not in text(result)


@EVERY
def test_declared_private_repos_the_listing_shows_print_no_private_line(
    sync: Sync,
) -> None:
    forge = forge_of()
    forge.scopes = ["read:org", "repo"]
    result = sync(conf(), context(forge), True)
    assert result.code == 0
    assert "UNREAD" not in text(result)


@EVERY
def test_a_narrowed_run_that_does_not_name_a_missing_private_repo_prints_no_line_for_it(
    sync: Sync,
) -> None:
    forge = forge_of(("webapp", False, 101))
    result = sync(conf(), context(forge, narrowed="only:webapp"), True)
    assert result.code == 0
    assert "vault" not in text(result)


@EVERY
def test_a_narrowed_run_that_names_a_missing_private_repo_prints_it_unread_not_manual(
    sync: Sync,
) -> None:
    forge = forge_of(("webapp", False, 101))
    result = sync(conf(), context(forge, narrowed="only:vault"), True)
    assert result.code == 3
    assert "UNREAD  vault (orgs/o/repos): org.yml declares it private" in text(result)
    assert "MANUAL" not in text(result)


def check(
    forge_scopes: list[str] | None,
    listed: list[str],
    *,
    private: tuple[str, ...] = ("vault",),
    narrowed: str = "all",
) -> tuple[Report, list[str]]:
    """The private check alone, on a listing of ``listed``."""
    forge = forge_of()
    forge.scopes = forge_scopes
    report = Report(dry_run=True)
    repos = [Listed(name, "public", 1) for name in listed]
    ctx = context(forge, private=private, narrowed=narrowed)
    return report, private_check(report, ctx, "o", repos)


def test_an_unread_line_raises_no_drift() -> None:
    report = Report(dry_run=True)
    report.unreadable("vault rulesets (repos/o/vault/rulesets): Not Found (HTTP 404)")
    assert report.lines == [
        "UNREAD  vault rulesets (repos/o/vault/rulesets): Not Found (HTTP 404)"
    ]
    assert (report.drift, report.unread) == (0, 1)


def test_a_manual_line_beside_an_unread_line_exits_1_not_3() -> None:
    report = Report(dry_run=True)
    report.manual("app the-bot: not installed on the org at all")
    report.unreadable("vault rulesets (repos/o/vault/rulesets): Not Found (HTTP 404)")
    result = report.result("Converged.")
    assert result.code == 1
    assert result.lines[-1] == "Drift remains — see DRIFT/MANUAL lines above."


NO_SCOPES = (
    "UNREAD  the private repositories (orgs/o/repos): gh's token lacks the repo"
    " scope (it holds: none), so the listing shows none of them."
    " Refresh it: gh auth refresh -s repo"
)
VAULT_MISSED = (
    "UNREAD  vault (orgs/o/repos): org.yml declares it private, and the org's"
    " repo listing lacks it. gh's token may not see it, or it is archived"
    " or not created yet"
)


@EVERY
def test_a_token_that_names_no_scopes_at_all_lacks_repo_too(sync: Sync) -> None:
    report, missed = check([], ["webapp", "vault"])
    assert report.lines == [NO_SCOPES]
    assert missed == ["vault"]
    forge = forge_of()
    forge.scopes = []
    result = sync(conf(), context(forge), True)
    assert result.code == 3
    assert [line for line in result.lines if line.startswith("UNREAD")] == [NO_SCOPES]
    assert result.lines[-1] == NOT_VERIFIED
    assert log(forge) == ""


@EVERY
def test_scopes_that_cannot_be_read_judge_the_listing_against_the_org_file(
    sync: Sync,
) -> None:
    report, missed = check(None, ["webapp"])
    assert report.lines == [VAULT_MISSED]
    assert missed == ["vault"]
    forge = forge_of(("webapp", False, 101))
    forge.scopes = None
    result = sync(conf(), context(forge), True)
    assert result.code == 3
    assert [line for line in result.lines if line.startswith("UNREAD")] == [
        VAULT_MISSED
    ]
    assert result.lines[-1] == NOT_VERIFIED
    assert log(forge) == ""


def test_a_refused_read_of_the_scopes_goes_on_to_the_org_file() -> None:
    forge = forge_of()
    forge.scopes = ["public_repo"]
    forge.refuse["user"] = "Resource not accessible by integration (HTTP 403)"
    report = Report(dry_run=True)
    missed = private_check(report, context(forge), "o", [])
    assert missed == ["vault"]
    assert report.lines[0].startswith("UNREAD  vault (orgs/o/repos): org.yml declares")


@pytest.mark.parametrize("name", ["settings", "collaborators"])
def test_a_reconciler_whose_scope_read_is_refused_judges_the_org_file_and_exits_3(
    name: str,
) -> None:
    """The scopes, which lack repo, are never read: the org file decides."""
    forge = forge_of(("webapp", False, 101))
    forge.scopes = ["public_repo", "read:org"]
    forge.refuse["user"] = "Resource not accessible by integration (HTTP 403)"
    result = SYNCS[name](conf(), context(forge), True)
    assert result.code == 3
    assert [line for line in result.lines if line.startswith("UNREAD")] == [
        VAULT_MISSED
    ]
    assert "repo scope" not in text(result)
    assert result.lines[-1] == NOT_VERIFIED
    assert log(forge) == ""
    applied = SYNCS[name](conf(), context(forge), False)
    assert applied.code == 3
    assert forge.writes() == []


def test_the_scope_judged_is_the_runs_own_narrowing() -> None:
    """
    No run judges more private repositories than it covers.

    Meta's Bash check took the scope apart from SYNC_REPOS, and only its
    environments reconciler, which pandoscope does not port, passed ``all``;
    the four reconcilers passed their narrowing, as ``private_check`` takes it.
    """
    private = ("vault", "ledger")
    assert check(None, ["webapp"], private=private)[1] == ["vault", "ledger"]
    assert check(None, ["webapp"], private=private, narrowed="only:webapp")[1] == []
    assert check(None, ["webapp"], private=private, narrowed="except:vault")[1] == [
        "ledger"
    ]


def test_a_narrowed_check_judges_only_its_repos() -> None:
    assert check(None, ["webapp"], narrowed="only:webapp")[1] == []
    assert check(["public_repo"], ["webapp"], narrowed="only:webapp")[1] == []
    report, missed = check(["public_repo"], ["webapp"], narrowed="only:vault")
    assert missed == ["vault"]
    assert report.lines[0].startswith("UNREAD  the private repositories")


def test_no_private_repo_declared_and_none_listed_prints_no_line() -> None:
    report, missed = check(None, ["webapp"], private=())
    assert (report.lines, missed) == ([], [])
