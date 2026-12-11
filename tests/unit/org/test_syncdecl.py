"""What the reconcilers converge an org on, and how one repository's run reports."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.org.orgconf import rules_for
from pandoscope.org.orgsection import (
    MERGE_BOT,
    RULESETS,
    Board,
    OrgSection,
    ReleaseBot,
    Secret,
    Variable,
)
from pandoscope.org.plan import Repo
from pandoscope.org.planfile import read_plan
from pandoscope.org.reconcile import Outcome
from pandoscope.org.rulesetbodies import BODIES
from pandoscope.org.syncdecl import SETTINGS, declared, private
from pandoscope.org.syncreport import Result
from pandoscope.org.syncrun import outcome, reconcile_repo

from .synchelp import forge_of

PLAN = [
    Repo("meta", "Org config."),
    Repo("waybill", "Orders.", direct_pushes=True),
    Repo("site", "The site.", private=False),
]


def section(protection: str = RULESETS, *, bot: bool = True) -> OrgSection:
    return OrgSection(
        "team",
        protection,
        Board("o", "https://github.com/orgs/o/projects/1"),
        ReleaseBot("o-release-bot", "o-release-bot" if bot else None, "Iv1.x"),
        [Variable("BOT_MERGE_ENABLED", "true", "only:meta")],
        [Secret("LABELS_TOKEN")],
    )


def test_every_repository_gets_pandoscopes_settings() -> None:
    conf = declared("o", section(), PLAN)
    found = [
        (r.name, r.value) for r in rules_for(conf, "waybill") if r.kind == "setting"
    ]
    assert found == list(SETTINGS)


def test_the_rulesets_that_protect_main_leave_out_repositories_with_direct_pushes() -> (
    None
):
    conf = declared("o", section(), PLAN)
    names = {rule.name: rule.scope for rule in conf.rules if rule.kind == "ruleset"}
    assert names == {
        "verified-signatures": "all",
        "protect-main": "except:waybill",
        "require-ci-ok": "except:waybill",
        "protect-release-tags": "all",
    }
    assert set(names) <= set(BODIES)


@pytest.mark.parametrize("protection", [MERGE_BOT, "none"])
def test_without_protection_by_rulesets_no_ruleset_protects_main(
    protection: str,
) -> None:
    conf = declared("o", section(protection), PLAN)
    names = [rule.name for rule in conf.rules if rule.kind == "ruleset"]
    assert names == ["verified-signatures", "protect-release-tags"]


def test_with_no_direct_pushes_the_gated_rulesets_cover_every_repository() -> None:
    conf = declared("o", section(), PLAN[:1])
    assert {r.scope for r in conf.rules if r.kind == "ruleset"} == {"all"}


def test_the_credentials_are_the_sections_with_the_derived_ones() -> None:
    conf = declared("o", section(), PLAN)
    found = [
        (r.kind, r.name, r.scope, r.value)
        for r in conf.rules
        if r.kind in ("var", "secret")
    ]
    assert found == [
        ("var", "RELEASE_BOT_CLIENT_ID", "all", "Iv1.x"),
        ("var", "PROJECT_BOARD_URL", "all", "https://github.com/orgs/o/projects/1"),
        ("var", "BOT_MERGE_ENABLED", "only:meta", "true"),
        ("secret", "RELEASE_BOT_PRIVATE_KEY", "all", "RELEASE_BOT_PRIVATE_KEY.pem"),
        ("secret", "LABELS_TOKEN", "all", "LABELS_TOKEN"),
    ]
    assert (conf.apps, conf.switch, conf.managed_role) == (
        ["o-release-bot"],
        "BOT_MERGE_ENABLED",
        "triage",
    )


def test_before_the_release_bot_exists_nothing_of_it_is_declared() -> None:
    conf = declared("o", section(bot=False), PLAN)
    names = [rule.name for rule in conf.rules]
    assert "RELEASE_BOT_CLIENT_ID" not in names
    assert "RELEASE_BOT_PRIVATE_KEY" not in names
    assert conf.apps == []


def test_the_private_repositories_are_those_the_org_file_declares() -> None:
    assert private(PLAN) == ("meta", "waybill")


def test_an_outcome_keeps_the_reported_lines_and_the_code() -> None:
    lines = ["== repo: x ==", "OK      x a = b", "DRIFT   x c: d", "NOTE    x", ""]
    assert outcome("settings", Result(1, lines)) == Outcome(
        "settings", 1, ["DRIFT   x c: d"]
    )
    unread = ["UNREAD  x rulesets (p): Not Found (HTTP 404)", "Not verified"]
    assert outcome("rulesets", Result(3, unread)).code == 3


def test_a_run_stopped_on_a_read_is_one_unread_line_without_a_code() -> None:
    stopped = Result(2, ["error: cannot read orgs/o/repos (the org's repo listing)"])
    assert outcome("settings", stopped) == Outcome(
        "settings", None, ["UNREAD cannot read orgs/o/repos (the org's repo listing)"]
    )


def test_a_run_stopped_for_another_reason_raises_naming_it() -> None:
    with pytest.raises(RuntimeError, match="is not a scope"):
        outcome("settings", Result(2, ["SYNC_REPOS='x' is not a scope"]))


def test_one_repositorys_dry_run_narrows_every_reconciler_to_it(tmp_path: Path) -> None:
    forge = forge_of()
    forge.repos["vault"].settings = {"has_wiki": False}
    conf = declared("o", section(MERGE_BOT, bot=False), [Repo("vault", "V")])
    outcomes = reconcile_repo(
        conf,
        Repo("vault", "V"),
        run=forge,
        private=("vault",),
        secrets=tmp_path,
        dry_run=True,
    )
    assert [item.name for item in outcomes] == [
        "settings",
        "rulesets",
        "credentials",
        "collaborators",
    ]
    assert all("webapp" not in line for item in outcomes for line in item.lines)
    assert "DRIFT   vault allow_auto_merge: false, declared true (would fix)" in (
        outcomes[0].lines
    )
    assert (
        "MANUAL  vault secret LABELS_TOKEN: missing, and no file in .secrets/"
        " to set it from"
    ) in outcomes[2].lines
    assert forge.writes() == []


# The org file as the CLI writes it: what the reconcilers' private check reads.
ORG_FILE = """\
org: o
approvers: [human]
repos:
  - name: "vault"
    kind: plain
    purpose: Quoted, private by default.
  - name: site
    kind: plain
    purpose: "Says private: false, and is private all the same."
  - name: webapp
    kind: plain
    purpose: Public.
    private: false
  - name: docs
    kind: plain
    purpose: Public, as YAML 1.1 reads no.
    private: no
  - name: board
    kind: plain
    purpose: Public, in capitals.
    private: False
"""


def test_the_org_file_declares_private_what_it_does_not_say_is_public(
    tmp_path: Path,
) -> None:
    path = tmp_path / "org.yml"
    path.write_text(ORG_FILE)
    assert private(read_plan(path, "o")) == ("vault", "site")


def test_a_quoted_false_is_refused_not_read_as_public(tmp_path: Path) -> None:
    path = tmp_path / "org.yml"
    path.write_text(ORG_FILE.replace("    private: false\n", '    private: "false"\n'))
    with pytest.raises(ValueError, match=r"repo='webapp' has private='false'"):
        read_plan(path, "o")


def test_an_org_file_for_another_org_is_refused_not_read_as_no_private_repo(
    tmp_path: Path,
) -> None:
    path = tmp_path / "org.yml"
    path.write_text(ORG_FILE.replace("org: o\n", "org: other\n"))
    with pytest.raises(ValueError, match=r"is for org='other', not org='o'"):
        read_plan(path, "o")
