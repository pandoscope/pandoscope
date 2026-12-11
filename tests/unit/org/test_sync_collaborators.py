"""
The collaborators reconciler against the fake forge (ported from its bats suite).

``webapp`` is public, ``vault`` and ``ledger`` private; the switch reaches
``vault`` only, and ``owner-human`` owns the org.
"""

from __future__ import annotations

from pandoscope.org.syncreport import Result

from .orgfake import OrgForge
from .syncfake import FORBIDDEN, NOT_FOUND
from .synchelp import collaborators, conf, context, forge_of, log, text

PRIVATE = ("vault", "ledger")


def org(vault: dict[str, str] | None = None) -> OrgForge:
    forge = forge_of(
        ("webapp", False, 101), ("vault", True, 102), ("ledger", True, 103)
    )
    forge.repos["vault"].variables["BOT_MERGE_ENABLED"] = "true"
    forge.repos["vault"].collaborators = dict(vault or {})
    return forge


def sync(forge: OrgForge, *, dry_run: bool = False, narrowed: str = "all") -> Result:
    declared = conf(switch="BOT_MERGE_ENABLED")
    return collaborators(
        declared, context(forge, private=PRIVATE, narrowed=narrowed), dry_run
    )


def test_a_non_owner_with_write_on_a_switched_private_repo_gets_the_managed_role() -> (
    None
):
    forge = org({"owner-human": "admin", "agent-bot": "write"})
    result = sync(forge)
    assert result.code == 0
    assert "FIXED   vault agent-bot: write, declared triage" in result.lines
    assert log(forge) == (
        "api PUT repos/o/vault/collaborators/agent-bot -f permission=triage"
    )
    assert forge.repos["vault"].collaborators["agent-bot"] == "triage"


def test_an_org_owner_is_reported_as_the_stated_limit_and_never_changed() -> None:
    forge = org({"owner-human": "admin"})
    result = sync(forge)
    assert result.code == 0
    assert "NOTE    vault owner-human: org owner keeps admin" in text(result)
    assert log(forge) == ""


def test_repos_without_the_switch_are_left_alone_public_or_private() -> None:
    forge = org()
    forge.repos["webapp"].collaborators = {"agent-bot": "admin"}
    forge.repos["ledger"].collaborators = {"agent-bot": "admin"}
    result = sync(forge)
    assert result.code == 0
    assert "OK      webapp: not switched, collaborators left alone" in result.lines
    assert "OK      ledger: not switched, collaborators left alone" in result.lines
    assert log(forge) == ""


def test_a_public_repo_carrying_the_switch_is_not_switched() -> None:
    forge = org()
    forge.repos["webapp"].variables["BOT_MERGE_ENABLED"] = "true"
    forge.repos["webapp"].collaborators = {"agent-bot": "admin"}
    result = sync(forge)
    assert "OK      webapp: not switched, collaborators left alone" in result.lines


def test_a_dry_run_reports_drift_changes_nothing_and_exits_1() -> None:
    forge = org({"agent-bot": "write"})
    result = sync(forge, dry_run=True)
    assert result.code == 1
    assert "DRIFT   vault agent-bot: write, declared triage (would fix)" in result.lines
    assert result.lines[-1] == "Drift remains. See the DRIFT and MANUAL lines above."
    assert log(forge) == ""


def test_a_converged_repo_reports_ok_per_collaborator_and_exits_0() -> None:
    result = sync(org({"agent-bot": "triage"}))
    assert result.code == 0
    assert "OK      vault agent-bot = triage" in result.lines
    assert result.lines[-1] == (
        "Converged: every switched repo holds its non-owners at triage."
    )


def test_a_narrowed_run_leaves_a_switched_repo_outside_it_unchanged() -> None:
    forge = org({"owner-human": "admin", "agent-bot": "write"})
    result = sync(forge, narrowed="only:webapp")
    assert result.code == 0
    assert "vault" not in text(result)
    assert log(forge) == ""


def test_a_failed_owner_listing_exits_2_and_names_the_read_not_drift() -> None:
    forge = org({"owner-human": "admin", "agent-bot": "write"})
    forge.refuse["orgs/o/members?role=admin"] = "Forbidden (HTTP 403)"
    result = sync(forge)
    assert result.code == 2
    assert result.lines[-1] == (
        "error: cannot read orgs/o/members?role=admin (the org's owners)"
        " with this token; nothing was checked"
    )
    assert "Drift remains" not in text(result)
    assert log(forge) == ""


def test_a_variables_read_refused_with_403_is_unread_not_not_switched() -> None:
    forge = org({"agent-bot": "write"})
    forge.refuse["repos/o/vault/actions/variables"] = FORBIDDEN
    result = sync(forge)
    assert result.code == 3
    assert (
        "UNREAD  vault actions variables (repos/o/vault/actions/variables):"
        f" {FORBIDDEN}"
    ) in result.lines
    assert "vault: not switched" not in text(result)
    assert "MANUAL" not in text(result)
    assert "Converged" not in text(result)
    assert log(forge) == ""


def test_a_collaborator_listing_answered_404_is_unread_and_the_dry_run_exits_3() -> (
    None
):
    forge = org({"agent-bot": "write"})
    forge.refuse["repos/o/vault/collaborators*"] = NOT_FOUND
    result = sync(forge, dry_run=True)
    assert result.code == 3
    assert (
        "UNREAD  vault collaborators (repos/o/vault/collaborators?affiliation=direct):"
        f" {NOT_FOUND}"
    ) in result.lines
    assert "MANUAL" not in text(result)
