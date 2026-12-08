"""The rulesets reconciler against the fake forge (ported from its bats suite)."""

from __future__ import annotations

import copy
from typing import Any

from pandoscope.org.rulesetbodies import BODIES
from pandoscope.org.syncreport import Result
from pandoscope.org.syncrulesets import normalize, sync_rulesets

from .orgfake import OrgForge
from .syncfake import FORBIDDEN, NOT_FOUND, PLAN
from .synchelp import conf, context, forge_of, log, ruleset, text

SIGNED: dict[str, Any] = {
    "name": "signed",
    "target": "branch",
    "enforcement": "active",
    "conditions": {"ref_name": {"include": ["~ALL"], "exclude": []}},
    "rules": [{"type": "required_signatures"}],
    "bypass_actors": [],
}


def as_live(body: dict[str, Any]) -> dict[str, Any]:
    """The body as the forge returns it: decorated with server-owned fields."""
    return {
        **copy.deepcopy(body),
        "node_id": "R_x",
        "source": "o/x",
        "source_type": "Repository",
        "created_at": "2026-01-01",
        "updated_at": "2026-01-01",
        "_links": {},
    }


def org(*, webapp: bool = True, vault_public: bool = False) -> OrgForge:
    forge = forge_of(("webapp", False, 101), ("vault", not vault_public, 102))
    if webapp:
        forge.repos["webapp"].rulesets[11] = as_live(SIGNED)
    return forge


def sync(
    forge: OrgForge,
    *,
    dry_run: bool = False,
    scope: str = "all",
    narrowed: str = "all",
    body: dict[str, Any] = SIGNED,
) -> Result:
    declared = conf(ruleset("signed", scope))
    ctx = context(forge, narrowed=narrowed)
    return sync_rulesets(declared, ctx, {"signed": body}, dry_run=dry_run)


def test_a_converged_org_reports_ok_everywhere_and_exits_0() -> None:
    forge = org(vault_public=True)
    forge.repos["vault"].rulesets[22] = as_live(SIGNED)
    result = sync(forge, dry_run=True)
    assert result.code == 0
    assert "OK      webapp ruleset 'signed'" in result.lines
    assert result.lines[-1].startswith("Converged")
    assert log(forge) == ""


def test_a_missing_ruleset_is_created_and_a_dry_run_only_names_it() -> None:
    forge = org(vault_public=True)
    result = sync(forge, dry_run=True)
    assert result.code == 1
    assert "DRIFT   vault ruleset 'signed': missing (would fix)" in result.lines
    assert log(forge) == ""
    result = sync(forge)
    assert result.code == 0
    assert log(forge).startswith("api POST repos/o/vault/rulesets --input ")
    assert normalize(forge.repos["vault"].rulesets[101]) == normalize(SIGNED)


def test_a_differing_ruleset_body_is_updated_in_place() -> None:
    forge = org(vault_public=True)
    forge.repos["webapp"].rulesets[11]["enforcement"] = "evaluate"
    forge.repos["vault"].rulesets[22] = as_live(SIGNED)
    result = sync(forge)
    assert result.code == 0
    assert (
        "FIXED   webapp ruleset 'signed': differs from the canonical body"
        in result.lines
    )
    assert log(forge).startswith("api PUT repos/o/webapp/rulesets/11 --input ")


def test_server_owned_fields_and_rule_order_never_read_as_drift() -> None:
    two = {**SIGNED, "rules": [{"type": "required_signatures"}, {"type": "deletion"}]}
    reversed_rules = [{"type": "deletion"}, {"type": "required_signatures"}]
    forge = org(webapp=False, vault_public=True)
    for name, number in (("webapp", 11), ("vault", 22)):
        forge.repos[name].rulesets[number] = {
            **as_live(two),
            "rules": reversed_rules,
        }
    assert sync(forge, dry_run=True, body=two).code == 0


def test_an_out_of_scope_managed_ruleset_is_deleted() -> None:
    forge = org(vault_public=True)
    forge.repos["vault"].rulesets[22] = as_live(SIGNED)
    result = sync(forge, scope="only:webapp")
    assert result.code == 0
    assert log(forge) == "api DELETE repos/o/vault/rulesets/22"
    assert (
        "FIXED   vault ruleset 'signed': outside the ruleset's scope 'only:webapp'"
        in result.lines
    )


def test_an_unmanaged_ruleset_is_reported_never_deleted() -> None:
    forge = org(vault_public=True)
    forge.repos["vault"].rulesets[22] = as_live(SIGNED)
    forge.repos["webapp"].rulesets[33] = {"name": "house-rule", "rules": []}
    result = sync(forge)
    assert result.code == 1
    assert "DRIFT   webapp ruleset 'house-rule': not declared in the config" in (
        text(result)
    )
    assert log(forge) == ""


def test_a_private_repo_the_plan_refuses_is_a_note_an_unlistable_public_unread() -> (
    None
):
    forge = org()
    result = sync(forge, dry_run=True)
    # The private repo's missing rulesets are the plan's fact, not drift.
    assert result.code == 0
    assert (
        "NOTE    vault: rulesets are unavailable on private repos under the current"
        " GitHub plan — nothing to converge"
    ) in result.lines
    forge.refuse["repos/o/webapp/rulesets"] = ""
    result = sync(forge, dry_run=True)
    assert result.code == 3
    assert (
        "UNREAD  webapp rulesets (repos/o/webapp/rulesets):"
        " gh api exited 1 and gave no reason"
    ) in result.lines
    assert "MANUAL" not in text(result)


def test_a_ruleset_listing_refused_with_403_is_unread_and_the_dry_run_exits_3() -> None:
    forge = org(webapp=False, vault_public=True)
    forge.repos["vault"].rulesets[22] = as_live(SIGNED)
    forge.refuse["repos/o/webapp/rulesets"] = FORBIDDEN
    result = sync(forge, dry_run=True)
    assert result.code == 3
    assert f"UNREAD  webapp rulesets (repos/o/webapp/rulesets): {FORBIDDEN}" in (
        result.lines
    )
    assert "MANUAL" not in text(result)
    assert "Converged" not in text(result)


def test_a_ruleset_body_answered_404_is_unread_and_no_put_goes_over_it() -> None:
    forge = org(vault_public=True)
    forge.repos["vault"].rulesets[22] = as_live(SIGNED)
    forge.refuse["repos/o/webapp/rulesets/11"] = NOT_FOUND
    result = sync(forge)
    assert result.code == 3
    assert (
        f"UNREAD  webapp ruleset 'signed' (repos/o/webapp/rulesets/11): {NOT_FOUND}"
        in result.lines
    )
    assert log(forge) == ""


def test_a_narrowed_run_neither_reads_nor_changes_a_repo_outside_it() -> None:
    forge = org(vault_public=True)
    # Out of the ruleset's scope: a run over the whole org deletes it.
    forge.repos["vault"].rulesets[22] = as_live(SIGNED)
    result = sync(forge, scope="only:webapp", narrowed="only:webapp")
    assert result.code == 0
    assert "vault" not in text(result)
    assert log(forge) == ""
    assert not any("repos/o/vault" in " ".join(cmd) for cmd in forge.calls)


def test_a_manual_line_beside_a_refused_read_exits_1_not_3() -> None:
    forge = org()
    forge.refuse["repos/o/webapp/rulesets"] = FORBIDDEN
    result = sync(forge, dry_run=True, narrowed="only:webapp,webap")
    assert result.code == 1
    assert "MANUAL  webap: named by SYNC_REPOS" in text(result)
    assert f"UNREAD  webapp rulesets (repos/o/webapp/rulesets): {FORBIDDEN}" in (
        result.lines
    )


def test_a_private_repos_listing_refused_otherwise_is_unread_not_the_note() -> None:
    forge = org()
    forge.refuse["repos/o/vault/rulesets"] = FORBIDDEN
    result = sync(forge, dry_run=True)
    assert result.code == 3
    assert f"UNREAD  vault rulesets (repos/o/vault/rulesets): {FORBIDDEN}" in (
        result.lines
    )
    assert "NOTE    vault: rulesets are unavailable" not in text(result)


def test_a_private_repos_listing_answered_404_is_unread_not_the_plans_note() -> None:
    forge = org()
    forge.refuse["repos/o/vault/rulesets"] = NOT_FOUND
    result = sync(forge, dry_run=True)
    assert result.code == 3
    assert f"UNREAD  vault rulesets (repos/o/vault/rulesets): {NOT_FOUND}" in (
        result.lines
    )
    assert "NOTE    vault: rulesets are unavailable" not in text(result)


def test_the_plans_own_words_are_what_makes_the_note() -> None:
    forge = org()
    forge.refuse["repos/o/vault/rulesets"] = PLAN
    result = sync(forge, dry_run=True)
    assert result.code == 0
    assert "NOTE    vault: rulesets are unavailable on private repos" in text(result)


def test_pandoscopes_bodies_compare_equal_to_themselves_as_the_forge_returns_them() -> (
    None
):
    for body in BODIES.values():
        reordered = {**as_live(body), "rules": list(reversed(body["rules"]))}
        assert normalize(reordered) == normalize(body)
