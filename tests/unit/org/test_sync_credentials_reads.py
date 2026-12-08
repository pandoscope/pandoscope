"""
The credentials reconciler's refused reads and narrowed runs (from its bats suite).

An unread listing must never read as an empty one: nothing is set over it.
"""

from __future__ import annotations

from pathlib import Path

from pandoscope.org.orgconf import OrgConf
from pandoscope.org.syncreport import NOT_VERIFIED, Result

from .forgefake import LiveRepo
from .orgfake import OrgForge
from .syncfake import FORBIDDEN, NOT_FOUND
from .synchelp import (
    conf,
    context,
    credentials,
    credentials_org,
    log,
    secret,
    text,
    var,
)


def sync(
    forge: OrgForge,
    declared: OrgConf,
    secrets: Path,
    *,
    dry_run: bool = False,
    narrowed: str = "all",
) -> Result:
    ctx = context(forge, narrowed=narrowed, secrets=secrets)
    return credentials(declared, ctx, dry_run)


def bare(forge: OrgForge) -> OrgForge:
    """``forge`` without any credential: for a declaration of one variable."""
    forge.org_variables, forge.org_secrets = {}, {}
    for repo in forge.repos.values():
        repo.variables, repo.secrets = {}, {}
    return forge


def test_an_unreadable_installation_repo_list_is_unread_not_installed_nowhere(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.selected_installs["the-bot"] = (77, None)
    result = sync(forge, declared, tmp_path, dry_run=True)
    assert result.code == 3
    assert (
        "UNREAD  app the-bot's repositories (user/installations/77/repositories):"
        " gh api exited 1 and gave no reason"
    ) in result.lines
    assert "not installed on" not in text(result)
    assert "MANUAL" not in text(result)


def test_an_installation_repo_list_refused_with_403_is_unread_with_the_reason(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.selected_installs["the-bot"] = (77, ["webapp", "vault"])
    forge.refuse["user/installations/77/repositories"] = FORBIDDEN
    result = sync(forge, declared, tmp_path, dry_run=True)
    assert result.code == 3
    assert (
        "UNREAD  app the-bot's repositories (user/installations/77/repositories):"
        f" {FORBIDDEN}"
    ) in result.lines
    assert "MANUAL" not in text(result)
    assert result.lines[-1] == NOT_VERIFIED


def test_an_installation_listing_answered_404_is_unread_not_not_installed_at_all(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.refuse["orgs/o/installations"] = NOT_FOUND
    result = sync(forge, declared, tmp_path, dry_run=True)
    assert result.code == 3
    assert (
        f"UNREAD  the org's app installations (orgs/o/installations): {NOT_FOUND}"
        in result.lines
    )
    assert "not installed on the org at all" not in text(result)
    assert "MANUAL" not in text(result)


def test_org_variables_answered_404_are_unread_and_nothing_is_set_over_them(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.org_variables = {}
    forge.refuse["orgs/o/actions/variables"] = NOT_FOUND
    result = sync(forge, declared, tmp_path)
    assert result.code == 3
    assert (
        f"UNREAD  the org's variables (orgs/o/actions/variables): {NOT_FOUND}"
        in result.lines
    )
    assert "org var BOT_ID: missing" not in text(result)
    assert log(forge) == ""


def test_org_secrets_refused_with_403_are_unread_and_nothing_is_set_over_them(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.org_secrets = {}
    forge.refuse["orgs/o/actions/secrets"] = FORBIDDEN
    result = sync(forge, declared, tmp_path)
    assert result.code == 3
    assert f"UNREAD  the org's secrets (orgs/o/actions/secrets): {FORBIDDEN}" in (
        result.lines
    )
    assert log(forge) == ""


def test_a_repos_variables_answered_404_are_unread_and_nothing_is_set_over_them(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    del forge.repos["vault"].variables["BOT_ID"]
    forge.refuse["repos/o/vault/actions/variables"] = NOT_FOUND
    result = sync(forge, declared, tmp_path)
    assert result.code == 3
    assert (
        f"UNREAD  vault variables (repos/o/vault/actions/variables): {NOT_FOUND}"
        in result.lines
    )
    assert "vault var BOT_ID: missing" not in text(result)
    assert log(forge) == ""


def test_a_repos_secrets_refused_with_403_are_unread_and_nothing_is_set_over_them(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    del forge.repos["vault"].secrets["BOT_KEY"]
    forge.refuse["repos/o/vault/actions/secrets"] = FORBIDDEN
    result = sync(forge, declared, tmp_path)
    assert result.code == 3
    assert (
        f"UNREAD  vault secrets (repos/o/vault/actions/secrets): {FORBIDDEN}"
        in result.lines
    )
    assert log(forge) == ""


def test_a_refused_selection_of_an_except_scoped_variable_is_unread_nothing_set(
    tmp_path: Path,
) -> None:
    forge = bare(credentials_org(tmp_path)[0])
    forge.repos["site"] = LiveRepo("site", False, "", id=103)
    forge.org_variables = {"FLAG": "on"}
    forge.org_variable_vis = {"FLAG": "selected"}
    forge.org_variable_repos = {"FLAG": ["site"]}
    forge.repos["vault"].variables = {"FLAG": "on"}
    forge.refuse["orgs/o/actions/variables/FLAG/repositories"] = FORBIDDEN
    declared = conf(var("FLAG", "on", "except:webapp"), apps=("the-bot",))
    result = sync(forge, declared, tmp_path)
    assert result.code == 3
    assert (
        "UNREAD  org var FLAG's selected repositories"
        f" (orgs/o/actions/variables/FLAG/repositories): {FORBIDDEN}"
    ) in result.lines
    assert log(forge) == ""


def test_shadows_on_public_repos_survive_while_an_org_level_read_is_refused(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.repos["webapp"].variables["BOT_ID"] = "stale-id"
    forge.refuse["orgs/o/actions/secrets"] = FORBIDDEN
    result = sync(forge, declared, tmp_path)
    assert "UNREAD  the org's secrets" in text(result)
    assert log(forge) == ""


def test_a_missed_private_repo_beside_a_refused_read_exits_3(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    del forge.repos["vault"]
    forge.refuse["orgs/o/actions/variables"] = FORBIDDEN
    result = sync(forge, declared, tmp_path, dry_run=True)
    assert result.code == 3
    assert "UNREAD  vault (orgs/o/repos): org.yml declares it private" in text(result)
    assert (
        f"UNREAD  the org's variables (orgs/o/actions/variables): {FORBIDDEN}"
        in result.lines
    )


def test_a_narrowed_run_leaves_org_level_state_and_repos_outside_it_alone(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    del forge.org_variables["BOT_ID"]
    del forge.repos["vault"].variables["STORE"]
    result = sync(forge, declared, tmp_path, narrowed="only:webapp")
    assert result.code == 0
    assert "vault" not in text(result)
    assert "BOT_ID" not in text(result)
    assert log(forge) == ""


def test_a_narrowed_run_places_the_admitted_repos_declared_variables(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    declared.rules.insert(2, var("VAULT_URL", "https://vault", "only:vault"))
    del forge.repos["vault"].variables["BOT_ID"]
    result = sync(forge, declared, tmp_path, narrowed="only:vault")
    assert result.code == 0
    assert log(forge).splitlines() == [
        "variable set BOT_ID --repo o/vault --body id-123",
        "variable set VAULT_URL --repo o/vault --body https://vault",
    ]
    # The org level is read, never written, and never reported on.
    assert "org var" not in text(result)


def test_a_narrowed_run_resolves_an_adopted_value_from_the_org_without_writing_it(
    tmp_path: Path,
) -> None:
    forge = bare(credentials_org(tmp_path)[0])
    forge.org_variables = {"BOARD": "https://board"}
    declared = conf(var("BOARD", "@adopt"), apps=("the-bot",))
    result = sync(forge, declared, tmp_path, narrowed="only:vault")
    assert result.code == 0
    assert log(forge) == "variable set BOARD --repo o/vault --body https://board"


def test_a_narrowed_run_reports_an_adopted_value_found_nowhere_as_manual(
    tmp_path: Path,
) -> None:
    forge = bare(credentials_org(tmp_path)[0])
    declared = conf(var("BOARD", "@adopt"), apps=("the-bot",))
    result = sync(forge, declared, tmp_path, narrowed="only:vault")
    assert result.code == 1
    assert (
        "MANUAL  var BOARD: value is @adopt but no current value exists anywhere"
        " in its scope — set it once by hand"
    ) in result.lines
    assert log(forge) == ""


def test_an_only_scoped_adopted_value_comes_from_the_first_listed_repo_that_holds_it(
    tmp_path: Path,
) -> None:
    forge = bare(credentials_org(tmp_path)[0])
    forge.repos["webapp"].variables = {"SITE": "https://site"}
    declared = conf(var("SITE", "@adopt", "only:vault,webapp"), apps=("the-bot",))
    result = sync(forge, declared, tmp_path)
    assert result.code == 0
    assert log(forge) == "variable set SITE --repo o/vault --body https://site"


def test_a_narrowed_run_reports_a_shadowing_copy_as_drift_and_deletes_nothing(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.repos["webapp"].variables["BOT_ID"] = "id-123"
    forge.repos["webapp"].secrets["BOT_KEY"] = "2026-12-01T00:00:00Z"
    result = sync(forge, declared, tmp_path, narrowed="only:webapp")
    assert result.code == 1
    assert "DRIFT   webapp var BOT_ID: repo-level copy shadows the org value" in (
        text(result)
    )
    assert "deletion deferred" in text(result)
    assert "DRIFT   webapp secret BOT_KEY: repo-level copy shadows the org secret" in (
        text(result)
    )
    assert log(forge) == ""


def test_a_narrowed_run_leaves_alone_an_adopted_value_none_of_its_repos_carries(
    tmp_path: Path,
) -> None:
    # webapp is public: the org copy covers it, so an unresolvable @adopt is
    # the whole org's run's MANUAL, not this one's.
    forge = bare(credentials_org(tmp_path)[0])
    declared = conf(var("BOARD", "@adopt"), apps=("the-bot",))
    result = sync(forge, declared, tmp_path, narrowed="only:webapp")
    assert result.code == 0
    assert "BOARD" not in text(result)
    assert log(forge) == ""


def test_a_listed_repo_is_converged_while_its_misspelt_neighbour_is_manual(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    result = sync(forge, declared, tmp_path, dry_run=True, narrowed="only:vault,vualt")
    assert result.code == 1
    assert "== repo: vault (private) ==" in result.lines
    assert "MANUAL  vualt: named by SYNC_REPOS" in text(result)
    assert "MANUAL  vault" not in text(result)


def test_a_narrowed_run_adds_its_repo_to_the_apps_installation(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    declared.rules.append(secret("ONLY_HERE", "ONLY_HERE", "only:webapp"))
    forge.repos["webapp"].secrets["ONLY_HERE"] = "2026-12-01T00:00:00Z"
    forge.selected_installs["the-bot"] = (77, [])
    result = sync(forge, declared, tmp_path, narrowed="only:vault")
    assert result.code == 0
    assert log(forge) == "api PUT user/installations/77/repositories/102"
