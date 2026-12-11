"""The settings reconciler against the fake forge (ported from its bats suite)."""

from __future__ import annotations

from typing import Any

from pandoscope.org.orgconf import OrgConf
from pandoscope.org.syncreport import NOT_VERIFIED, Result

from .orgfake import OrgForge
from .synchelp import conf, context, forge_of, log, setting, settings, text

CONVERGED = {
    "delete_branch_on_merge": True,
    "allow_squash_merge": False,
    "has_wiki": False,
    "allow_merge_commit": True,
}


def declared() -> OrgConf:
    return conf(
        setting("delete_branch_on_merge", "true"),
        setting("allow_squash_merge", "false"),
        setting("has_wiki", "false", "except:vault"),
    )


def org(vault: dict[str, Any] | None = None) -> OrgForge:
    forge = forge_of()
    forge.repos["webapp"].settings = dict(CONVERGED)
    forge.repos["vault"].settings = dict(CONVERGED if vault is None else vault)
    return forge


def sync(forge: OrgForge, *, dry_run: bool = False, narrowed: str = "all") -> Result:
    return settings(declared(), context(forge, narrowed=narrowed), dry_run)


def test_a_converged_org_reports_ok_everywhere_and_exits_0() -> None:
    forge = org()
    result = sync(forge)
    assert result.code == 0
    assert "OK      webapp delete_branch_on_merge = true" in result.lines
    assert result.lines[-1].startswith("Converged")
    assert log(forge) == ""


def test_a_dry_run_reports_the_drift_exits_1_and_touches_nothing() -> None:
    drifted = {"delete_branch_on_merge": False, "allow_squash_merge": False}
    forge = org({**drifted, "has_wiki": True})
    result = sync(forge, dry_run=True)
    assert result.code == 1
    assert (
        "DRIFT   vault delete_branch_on_merge: false, declared true (would fix)"
        in result.lines
    )
    assert log(forge) == ""


def test_apply_patches_exactly_the_drifted_setting_and_reports_fixed() -> None:
    forge = org({"delete_branch_on_merge": False, "allow_squash_merge": False})
    result = sync(forge)
    assert result.code == 0
    assert "FIXED   vault delete_branch_on_merge: false, declared true" in result.lines
    # The converged repo is not touched, nor has_wiki where its scope excepts vault.
    assert log(forge) == "api PATCH repos/o/vault -F delete_branch_on_merge=true"
    assert forge.repos["vault"].settings["delete_branch_on_merge"] is True


def test_a_string_setting_is_patched_as_a_string() -> None:
    forge = org()
    forge.repos["webapp"].settings["squash_merge_commit_title"] = "PR_TITLE"
    rule = setting("squash_merge_commit_title", "COMMIT_OR_PR_TITLE", "only:webapp")
    result = settings(conf(rule), context(forge), False)
    assert result.code == 0
    assert log(forge) == (
        "api PATCH repos/o/webapp -f squash_merge_commit_title=COMMIT_OR_PR_TITLE"
    )


def test_a_repo_the_scope_excepts_is_no_drift_where_it_diverges() -> None:
    forge = org({**CONVERGED, "has_wiki": True})
    result = sync(forge, dry_run=True)
    assert result.code == 0
    assert "vault has_wiki" not in text(result)


def test_a_setting_the_plan_does_not_expose_is_a_note_never_manual() -> None:
    forge = org({**CONVERGED, "delete_branch_on_merge": None})
    result = sync(forge, dry_run=True)
    assert result.code == 0
    assert (
        "NOTE    vault delete_branch_on_merge: not exposed on the current plan"
        " — nothing to converge"
    ) in result.lines
    assert "MANUAL" not in text(result)


def test_a_read_that_fails_without_a_reason_is_unread_and_says_gh_gave_none() -> None:
    forge = org()
    forge.refuse["repos/o/vault"] = ""
    result = sync(forge, dry_run=True)
    assert result.code == 3
    assert (
        "UNREAD  vault repository settings (repos/o/vault):"
        " gh api exited 1 and gave no reason"
    ) in result.lines
    assert "MANUAL" not in text(result)


def test_a_settings_read_refused_with_403_is_unread_and_the_dry_run_exits_3() -> None:
    forge = org()
    forge.refuse["repos/o/vault"] = "Resource not accessible by integration (HTTP 403)"
    result = sync(forge, dry_run=True)
    assert result.code == 3
    assert (
        "UNREAD  vault repository settings (repos/o/vault):"
        " Resource not accessible by integration (HTTP 403)"
    ) in result.lines
    assert "MANUAL" not in text(result)
    assert "Converged" not in text(result)
    assert result.lines[-1] == NOT_VERIFIED


def test_a_settings_read_answered_404_is_unread_in_an_apply_and_writes_nothing() -> (
    None
):
    forge = org({"delete_branch_on_merge": False})
    forge.refuse["repos/o/vault"] = "Not Found (HTTP 404)"
    result = sync(forge)
    assert result.code == 3
    assert (
        "UNREAD  vault repository settings (repos/o/vault): Not Found (HTTP 404)"
        in result.lines
    )
    assert log(forge) == ""


def test_drift_beside_a_refused_read_still_exits_1() -> None:
    forge = org()
    forge.repos["webapp"].settings["delete_branch_on_merge"] = False
    forge.refuse["repos/o/vault"] = "Resource not accessible by integration (HTTP 403)"
    result = sync(forge, dry_run=True)
    assert result.code == 1
    assert "DRIFT   webapp delete_branch_on_merge" in text(result)
    assert "UNREAD  vault repository settings" in text(result)


def test_a_manual_line_beside_a_refused_read_exits_1_not_3() -> None:
    forge = org()
    forge.refuse["repos/o/webapp"] = "Not Found (HTTP 404)"
    result = sync(forge, dry_run=True, narrowed="only:webapp,webap")
    assert result.code == 1
    assert "MANUAL  webap: named by SYNC_REPOS but not in the org's repo listing" in (
        text(result)
    )
    assert (
        "UNREAD  webapp repository settings (repos/o/webapp): Not Found (HTTP 404)"
        in result.lines
    )


def test_a_narrowed_run_leaves_a_drifted_repo_outside_it_unreported() -> None:
    forge = org({"delete_branch_on_merge": False})
    result = sync(forge, narrowed="only:webapp")
    assert result.code == 0
    assert "vault" not in text(result)
    assert log(forge) == ""
