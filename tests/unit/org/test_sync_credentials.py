"""
The credentials reconciler against the fake forge (ported from its bats suite).

Each case knocks a piece out of a converged org (``synchelp.credentials_org``)
and asserts both halves: what the report says and what was written.
Secret material never appears: the fake forge records names only.
"""

from __future__ import annotations

from pathlib import Path

from pandoscope.org.orgconf import OrgConf
from pandoscope.org.syncreport import Result

from .forgefake import LiveRepo
from .orgfake import OrgForge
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

# When a secret was last set, as the forge lists it.
UPDATED = "2026-12-01T00:00:00Z"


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


def test_a_converged_org_reports_ok_everywhere_and_exits_0(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    result = sync(forge, declared, tmp_path, dry_run=True)
    assert result.code == 0
    assert result.lines[-1] == "Converged: everything checked is in the desired state."
    assert "OK      app the-bot installed on all repositories" in result.lines
    assert log(forge) == ""


def test_a_dry_run_names_drift_but_touches_nothing(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    del forge.repos["vault"].variables["BOT_ID"]
    result = sync(forge, declared, tmp_path, dry_run=True)
    assert result.code == 1
    assert "DRIFT   vault var BOT_ID: missing (would fix)" in result.lines
    assert log(forge) == ""


def test_a_private_repos_missing_variable_and_secret_are_set(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    del forge.repos["vault"].variables["BOT_ID"]
    del forge.repos["vault"].secrets["BOT_KEY"]
    result = sync(forge, declared, tmp_path)
    assert result.code == 0
    assert log(forge).splitlines() == [
        "variable set BOT_ID --repo o/vault --body id-123",
        "secret set BOT_KEY --repo o/vault",
    ]


def test_secret_material_goes_to_gh_on_stdin_never_on_a_command_line(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    del forge.repos["vault"].secrets["BOT_KEY"]
    result = sync(forge, declared, tmp_path)
    written = [cmd for cmd in forge.writes() if cmd[0] == "bash"]
    assert len(written) == 1
    assert written[0][2] == 'exec gh secret set "$1" "${@:3}" < "$2"'
    assert not any("key material" in arg for cmd in forge.calls for arg in cmd)
    assert "key material" not in text(result)


def test_a_wrong_valued_variable_is_detected_and_fixed(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.repos["vault"].variables["BOT_ID"] = "id-OLD"
    result = sync(forge, declared, tmp_path)
    assert result.code == 0
    assert (
        "FIXED   vault var BOT_ID: repo has 'id-OLD', config wants 'id-123'"
        in result.lines
    )
    assert log(forge) == "variable set BOT_ID --repo o/vault --body id-123"


def test_a_variable_shadowing_the_org_value_on_a_public_repo_is_deleted(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.repos["webapp"].variables["BOT_ID"] = "stale-id"
    result = sync(forge, declared, tmp_path)
    assert result.code == 0
    assert log(forge) == "variable delete BOT_ID --repo o/webapp"


def test_a_shadowing_secret_is_reported_and_never_deleted(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.repos["webapp"].secrets["BOT_KEY"] = UPDATED
    result = sync(forge, declared, tmp_path)
    assert result.code == 1
    assert (
        "DRIFT   webapp secret BOT_KEY: outside the credential's scope 'all'"
        " (its content cannot be read: delete it by hand once nothing relies on it)"
    ) in result.lines
    assert log(forge) == ""
    # A regression guard: no call deletes a secret, in any form.
    assert not any(
        "delete" in arg and "secret" in " ".join(cmd)
        for cmd in forge.calls
        for arg in cmd
    )
    assert "BOT_KEY" in forge.repos["webapp"].secrets


def test_an_existing_secret_is_left_as_it_is(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    result = sync(forge, declared, tmp_path)
    assert result.code == 0
    assert (
        "OK      org secret BOT_KEY exists (content unverifiable, left as it is)"
        in result.lines
    )
    assert log(forge) == ""


def test_a_missing_secret_with_no_file_is_manual_not_a_crash(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    del forge.repos["vault"].secrets["BOT_KEY"]
    (tmp_path / "BOT_KEY.pem").unlink()
    result = sync(forge, declared, tmp_path)
    assert result.code == 1
    assert (
        "MANUAL  vault secret BOT_KEY: missing, and no file in .secrets/ to set it from"
        in result.lines
    )


def test_an_empty_secret_file_is_no_material_and_is_never_uploaded(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    del forge.org_secrets["BOT_KEY"]
    (tmp_path / "BOT_KEY.pem").write_text("")
    result = sync(forge, declared, tmp_path)
    assert result.code == 1
    assert "MANUAL  org secret BOT_KEY: missing, and no file in .secrets/" in (
        text(result)
    )
    assert log(forge) == ""


def test_an_adopted_variable_takes_the_org_value_and_mirrors_it_to_private_repos(
    tmp_path: Path,
) -> None:
    forge, _ = credentials_org(tmp_path)
    forge.org_variables = {"BOARD": "https://board"}
    forge.org_secrets = {}
    forge.repos["vault"].variables = {}
    forge.repos["vault"].secrets = {}
    result = sync(forge, conf(var("BOARD", "@adopt"), apps=("the-bot",)), tmp_path)
    assert result.code == 0
    assert log(forge) == "variable set BOARD --repo o/vault --body https://board"


def test_shadows_on_public_repos_survive_while_the_org_level_cannot_converge(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.org_variables["BOT_ID"] = "id-OLD"
    del forge.org_secrets["BOT_KEY"]
    (tmp_path / "BOT_KEY.pem").unlink()
    forge.repos["webapp"].variables["BOT_ID"] = "id-123"
    forge.repos["webapp"].secrets["BOT_KEY"] = UPDATED
    result = sync(forge, declared, tmp_path)
    assert result.code == 1
    assert "org has 'id-OLD', config wants 'id-123'" in text(result)
    assert "DRIFT   webapp var BOT_ID: repo-level copy shadows the org value" in (
        text(result)
    )
    assert "deletion deferred" in text(result)
    assert "DRIFT   webapp secret BOT_KEY: repo-level copy shadows the org secret" in (
        text(result)
    )
    assert log(forge) == "variable set BOT_ID --org o --body id-123 --visibility all"


def test_once_the_org_converges_in_the_same_run_shadow_deletion_proceeds(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.org_variables["BOT_ID"] = "id-OLD"
    forge.repos["webapp"].variables["BOT_ID"] = "id-123"
    result = sync(forge, declared, tmp_path)
    assert result.code == 0
    assert log(forge).splitlines() == [
        "variable set BOT_ID --org o --body id-123 --visibility all",
        "variable delete BOT_ID --repo o/webapp",
    ]


def test_a_credential_nobody_declared_is_drift_wherever_it_lives(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.org_variables["STRAY_ORG"] = "oops"
    forge.org_secrets["STRAY_ORG_SECRET"] = UPDATED
    forge.repos["vault"].variables["STRAY_REPO"] = "oops"
    forge.repos["vault"].secrets["STRAY_SECRET"] = UPDATED
    result = sync(forge, declared, tmp_path, dry_run=True)
    assert result.code == 1
    assert (
        "DRIFT   org var STRAY_ORG: not declared in org.yml (value 'oops')"
        " — declare it or delete it"
    ) in result.lines
    assert "DRIFT   org secret STRAY_ORG_SECRET: not declared in org.yml" in (
        text(result)
    )
    assert (
        "DRIFT   vault var STRAY_REPO: not declared in org.yml (value 'oops')"
        " — declare it (e.g. scope 'only:vault') or delete it"
    ) in result.lines
    assert "DRIFT   vault secret STRAY_SECRET: not declared in org.yml" in text(result)
    # Reported, never deleted: destruction stays a person's call.
    assert log(forge) == ""


def test_an_org_copy_of_an_only_scoped_credential_is_drift(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    declared.rules.append(var("SITE", "https://site", "only:webapp"))
    forge.repos["webapp"].variables["SITE"] = "https://site"
    forge.org_variables["SITE"] = "https://site"
    result = sync(forge, declared, tmp_path, dry_run=True)
    assert result.code == 1
    assert (
        "DRIFT   org var SITE: declared 'only:webapp' but set at org level"
        " (value 'https://site') — delete the org copy"
    ) in result.lines


def test_an_only_scoped_secret_is_expected_on_its_repos_and_drift_elsewhere(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    declared.rules.append(secret("COV_TOKEN", "COV_TOKEN", "only:webapp"))
    forge.repos["webapp"].secrets["COV_TOKEN"] = UPDATED
    result = sync(forge, declared, tmp_path, dry_run=True)
    # Present on its declared repo: fine, even without local material.
    assert result.code == 0
    assert "OK      webapp secret COV_TOKEN exists" in text(result)
    forge.repos["vault"].secrets["COV_TOKEN"] = UPDATED
    result = sync(forge, declared, tmp_path, dry_run=True)
    assert result.code == 1
    assert "vault secret COV_TOKEN: outside the credential's scope 'only:webapp'" in (
        text(result)
    )


def test_an_except_scoped_variable_selects_every_public_repo_but_the_excluded(
    tmp_path: Path,
) -> None:
    forge, _ = credentials_org(tmp_path)
    forge.repos["site"] = LiveRepo("site", False, "", id=103)
    forge.org_variables = {"FLAG": "on"}
    forge.org_secrets = {}
    forge.org_variable_vis = {"FLAG": "selected"}
    # The selection wrongly holds the excluded repo instead of site.
    forge.org_variable_repos = {"FLAG": ["webapp"]}
    forge.repos["vault"].variables = {}
    forge.repos["vault"].secrets = {}
    declared = conf(var("FLAG", "on", "except:webapp"), apps=("the-bot",))
    result = sync(forge, declared, tmp_path)
    assert result.code == 0
    assert log(forge).splitlines() == [
        "variable set FLAG --org o --body on --visibility selected --repos site",
        # The private repo, not excluded, gets its copy.
        "variable set FLAG --repo o/vault --body on",
    ]
    # The excluded repo carrying a copy is deleted once the org level converged.
    forge.calls.clear()
    forge.repos["webapp"].variables["FLAG"] = "on"
    result = sync(forge, declared, tmp_path)
    assert result.code == 0
    assert (
        "FIXED   webapp var FLAG: outside the credential's scope 'except:webapp'"
        in result.lines
    )
    assert log(forge) == "variable delete FLAG --repo o/webapp"


def test_an_org_variable_with_the_wrong_visibility_is_set_again(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.org_variable_vis["STORE"] = "private"
    result = sync(forge, declared, tmp_path, dry_run=True)
    assert (
        "DRIFT   org var STORE: visibility is 'private', scope needs 'all' (would fix)"
        in result.lines
    )


def test_an_uncovered_repo_is_added_to_the_app_installation(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.selected_installs["the-bot"] = (77, ["webapp"])
    result = sync(forge, declared, tmp_path, dry_run=True)
    assert result.code == 1
    assert "DRIFT   app the-bot: not installed on vault (would fix)" in result.lines
    assert log(forge) == ""
    result = sync(forge, declared, tmp_path)
    assert result.code == 0
    assert log(forge) == "api PUT user/installations/77/repositories/102"


def test_an_app_the_installation_listing_lacks_is_manual(tmp_path: Path) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.apps = []
    result = sync(forge, declared, tmp_path, dry_run=True)
    assert result.code == 1
    assert "MANUAL  app the-bot: not installed on the org at all" in result.lines
