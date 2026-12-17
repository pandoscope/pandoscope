"""The org section of org.yml and what the reconcilers declare from it (#96)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from pandoscope.org.blockyaml import dump
from pandoscope.org.orgconf import OrgConf
from pandoscope.org.orgsection import (
    MERGE_BOT,
    RULESETS,
    Board,
    OrgSection,
    ReleaseBot,
    Secret,
    Variable,
    default_section,
    holds_rulesets,
    parse_section,
    section_data,
)
from pandoscope.org.plan import default_plan
from pandoscope.org.planfile import read_plan, read_section
from pandoscope.org.syncdecl import declared

from .metafixture import ORG_YML
from .orgfake import ORG_SECTION

PLAN = default_plan("o", project="lean", description="A trial.", approvers=["human"])


def section(**changes: object) -> dict[str, object]:
    data: dict[str, object] = dict(yaml.safe_load(ORG_SECTION)["org_settings"])
    data.update(changes)
    return data


def test_a_section_round_trips_through_its_mapping() -> None:
    found = parse_section(Path("org.yml"), section())

    assert found.plan == "free"
    assert found.protection == MERGE_BOT
    assert found.release_bot == ReleaseBot(
        "o-release-bot",
        permissions={"contents": "write", "issues": "write", "metadata": "read"},
    )
    assert found.secrets == [
        Secret(
            "LABELS_TOKEN",
            "all",
            "a token with the repo scope, for the labels sync workflow",
        )
    ]
    assert parse_section(Path("org.yml"), section_data(found)) == found


def bot(**permissions: object) -> dict[str, object]:
    return {"release_bot": {"name": "o-release-bot", **permissions}}


def test_a_permissions_map_passes_the_shape_check() -> None:
    wanted = {"issues": "write", "organization_projects": "write", "actions": "read"}

    found = parse_section(Path("org.yml"), section(**bot(permissions=wanted)))

    assert found.release_bot.permissions == wanted


@pytest.mark.parametrize(
    ("permissions", "said"),
    [
        ({"issues": "admin"}, "release_bot.permissions has issues='admin'"),
        ({"issues": None}, "release_bot.permissions has issues=None"),
        ({}, "release_bot.permissions names no permission"),
        (["issues"], "release_bot.permissions is ['issues'], not a mapping"),
    ],
    ids=["unknown-level", "no-level", "empty", "a-list"],
)
def test_an_unknown_permission_or_level_fails_naming_the_key(
    permissions: object, said: str
) -> None:
    with pytest.raises(ValueError, match=r"org\.yml: org_settings") as error:
        parse_section(Path("org.yml"), section(**bot(permissions=permissions)))

    assert said in str(error.value)


@pytest.mark.xfail(strict=True, reason="red: #183")
def test_a_permission_the_list_does_not_know_passes_with_one_warning(
    capsys: pytest.CaptureFixture[str],
) -> None:
    wanted = {"dependabot_secrets": "read"}

    found = parse_section(Path("org.yml"), section(**bot(permissions=wanted)))

    assert found.release_bot.permissions == wanted
    warned = capsys.readouterr().err.splitlines()
    assert len(warned) == 1, warned
    assert "org_settings.release_bot.permissions" in warned[0]
    assert "dependabot_secrets" in warned[0]
    assert "label" in warned[0]


def test_a_known_permission_passes_without_a_word(
    capsys: pytest.CaptureFixture[str],
) -> None:
    parse_section(Path("org.yml"), section(**bot(permissions={"issues": "write"})))

    assert capsys.readouterr().err == ""


def test_a_release_bot_without_permissions_fails() -> None:
    with pytest.raises(
        ValueError, match=r"org_settings\.release_bot lacks permissions"
    ):
        parse_section(Path("org.yml"), section(**bot()))


def test_a_new_org_s_bot_gets_the_factory_permissions_with_issues_write() -> None:
    found = default_section(
        "o", PLAN, forge_plan="free", protection=MERGE_BOT, bot_name="o-release-bot"
    )

    assert found.release_bot.permissions == {
        "actions": "read",
        "contents": "write",
        "issues": "write",
        "metadata": "read",
        "organization_projects": "write",
        "pull_requests": "write",
        "workflows": "write",
    }


def test_init_writes_each_permission_with_its_reason_as_a_comment(
    tmp_path: Path,
) -> None:
    found = default_section(
        "o", PLAN, forge_plan="free", protection=MERGE_BOT, bot_name="o-release-bot"
    )

    text = dump({"org_settings": section_data(found)})

    lines = text.splitlines()
    start = lines.index("    permissions:") + 1
    listed = lines[start : start + len(found.release_bot.permissions)]
    assert all(" # " in line for line in listed), listed
    reason = "# a merge closes the tickets its pull request names"
    assert f"      issues: write                 {reason}" in listed
    path = tmp_path / "org.yml"
    path.write_text(ORG_YML.replace("repos:\n", text + "repos:\n"))
    read = read_section(path)
    assert read is not None
    assert read.release_bot.permissions == found.release_bot.permissions


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"plan": "gold"}, "plan='gold'"),
        ({"protection": "hope"}, "protection='hope'"),
        ({"release_bot": {"name": "b", "slug": "b"}}, "slug and client_id together"),
        ({"release_bot": {"name": "a b"}}, "name='a b'"),
        ({"board": {"title": "o", "url": "https://x"}}, "url='https://x'"),
        ({"variables": [{"name": "A", "value": "x", "scope": "some"}]}, "scope="),
        ({"variables": [{"name": "A", "value": "$(x)"}]}, "value="),
        ({"secrets": [{"name": "A"}, {"name": "A"}]}, "more than once"),
        ({"secrets": [{"name": "RELEASE_BOT_PRIVATE_KEY"}]}, "derives itself"),
        ({"color": "red"}, "unknown keys ['color']"),
    ],
)
def test_a_section_with_a_bad_value_is_refused_naming_it(
    changes: dict[str, object], said: str
) -> None:
    with pytest.raises(ValueError, match=r"org\.yml: org_settings") as error:
        parse_section(Path("org.yml"), section(**changes))

    assert said in str(error.value)


def test_the_org_file_reader_checks_and_reads_the_section(tmp_path: Path) -> None:
    path = tmp_path / "org.yml"
    path.write_text(ORG_YML.replace("repos:\n", ORG_SECTION + "repos:\n"))

    assert [repo.name for repo in read_plan(path, "o")] == ["meta", "waybill", "lean"]
    found = read_section(path)
    assert found is not None
    assert found.board == Board("o")
    path.write_text(ORG_YML.replace("repos:\n", "org_settings: {plan: gold}\nrepos:\n"))
    with pytest.raises(ValueError, match="org_settings lacks protection, board"):
        read_plan(path, "o")


def test_an_org_file_without_a_section_has_none(tmp_path: Path) -> None:
    path = tmp_path / "org.yml"
    path.write_text(ORG_YML)

    assert read_section(path) is None


def test_a_new_org_scopes_the_merge_bot_over_repos_without_direct_pushes() -> None:
    found = default_section(
        "o", PLAN, forge_plan="free", protection=MERGE_BOT, bot_name="o-release-bot"
    )

    assert (
        Variable(
            "BOT_MERGE_ENABLED",
            "true",
            "only:meta,lean,decision-memory,evidence-memory",
        )
        in found.variables
    )
    assert Variable("SESSION_MEMORY_REPO", "o/session-memory") in found.variables
    assert [item.name for item in found.secrets] == [
        "LABELS_TOKEN",
        "PUSH_BLOCKLIST",
        "PROJECT_BOARD_TOKEN",
    ]
    unprotected = default_section(
        "o", PLAN, forge_plan="free", protection="none", bot_name="o-release-bot"
    )
    assert "BOT_MERGE_ENABLED" not in [item.name for item in unprotected.variables]


def test_rulesets_hold_on_public_repositories_and_on_a_paid_plan() -> None:
    assert not holds_rulesets("free", private=True)
    assert holds_rulesets("free", private=False)
    assert holds_rulesets("team", private=True)


def full_section(protection: str = RULESETS) -> OrgSection:
    return OrgSection(
        "team",
        protection,
        Board("o", "https://github.com/orgs/o/projects/1"),
        ReleaseBot("o-release-bot", "o-release-bot", "Iv23abc"),
        [Variable("LABELS_SYNC_ENABLED", "true")],
        [Secret("LABELS_TOKEN")],
    )


def test_the_reconcilers_declare_the_sections_credentials_and_the_derived_ones() -> (
    None
):
    conf = declared("o", full_section(), PLAN)

    assert conf.org == "o"
    assert conf.apps == ["o-release-bot"]
    entries = [rule.entry for rule in conf.rules if rule.kind in ("var", "secret")]
    assert entries == [
        "var|RELEASE_BOT_CLIENT_ID|all|Iv23abc",
        "var|PROJECT_BOARD_URL|all|https://github.com/orgs/o/projects/1",
        "var|LABELS_SYNC_ENABLED|all|true",
        "secret|RELEASE_BOT_PRIVATE_KEY|all|RELEASE_BOT_PRIVATE_KEY.pem",
        "secret|LABELS_TOKEN|all|LABELS_TOKEN",
    ]


def test_without_the_app_and_the_board_the_reconcilers_declare_neither() -> None:
    bare = OrgSection("free", MERGE_BOT, Board("o"), ReleaseBot("o-release-bot"))

    conf = declared("o", bare, PLAN)

    assert conf.apps == []
    names = " ".join(rule.name for rule in conf.rules)
    assert "RELEASE_BOT" not in names
    assert "PROJECT_BOARD_URL" not in names


def test_rulesets_that_protect_main_are_declared_only_for_protection_rulesets() -> None:
    kept = declared("o", full_section(RULESETS), PLAN)
    dropped = declared("o", full_section(MERGE_BOT), PLAN)

    def scopes(conf: OrgConf) -> dict[str, str]:
        return {rule.name: rule.scope for rule in conf.rules if rule.kind == "ruleset"}

    assert scopes(kept)["protect-main"] == "except:session-memory,waybill"
    assert scopes(kept)["require-ci-ok"] == "except:session-memory,waybill"
    assert scopes(dropped) == {
        "verified-signatures": "all",
        "protect-release-tags": "all",
    }
