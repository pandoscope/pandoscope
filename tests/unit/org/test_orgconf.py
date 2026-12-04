"""An org's own settings files, read as meta's reconcilers read them (#77)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.org.orgconf import admits, read_org_conf, rules_for

from .metafixture import make_meta


@pytest.mark.parametrize(
    ("scope", "repo", "admitted"),
    [
        ("all", "lean", True),
        ("only:meta,lean", "lean", True),
        ("only:meta", "lean", False),
        ("except:waybill", "lean", True),
        ("except:waybill,lean", "lean", False),
    ],
)
def test_a_scope_admits_what_the_grammar_says(
    scope: str, repo: str, admitted: bool
) -> None:
    assert admits(scope, repo) is admitted


def test_a_scope_outside_the_grammar_is_refused() -> None:
    with pytest.raises(ValueError, match="any:lean"):
        admits("any:lean", "lean")


def test_the_confs_are_read_with_every_scoped_entry(tmp_path: Path) -> None:
    conf = read_org_conf(make_meta(tmp_path))

    assert conf.org == "o"
    assert conf.apps == ["o-release-bot"]
    assert conf.switch == "BOT_MERGE_ENABLED"
    assert conf.managed_role == "triage"
    kinds = [(rule.kind, rule.name, rule.value, rule.scope) for rule in conf.rules]
    assert ("setting", "has_wiki", "false", "all") in kinds
    assert ("ruleset", "protect-main", "protect-main.json", "except:waybill") in kinds
    assert ("var", "DOCS_SITE", "https://o.example", "only:meta") in kinds
    assert ("secret", "LABELS_TOKEN", "LABELS_TOKEN", "all") in kinds
    wiki = next(rule for rule in conf.rules if rule.name == "has_wiki")
    assert wiki.conf == "repo-settings.conf"
    assert wiki.entry == "has_wiki|false|all"


def test_the_rules_for_a_repo_are_those_whose_scope_admits_it(tmp_path: Path) -> None:
    conf = read_org_conf(make_meta(tmp_path))

    lean = {rule.name for rule in rules_for(conf, "lean")}
    waybill = {rule.name for rule in rules_for(conf, "waybill")}

    assert "DOCS_SITE" not in lean
    assert {"protect-main", "BOT_MERGE_ENABLED"} <= lean
    assert not {"protect-main", "BOT_MERGE_ENABLED"} & waybill


def test_confs_that_name_two_orgs_are_refused(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    conf = meta / "scripts" / "repo-settings.conf"
    conf.write_text(conf.read_text().replace('ORG="o"', 'ORG="other"'))
    with pytest.raises(ValueError, match="other"):
        read_org_conf(meta)


def test_a_missing_conf_is_refused_by_name(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    (meta / "scripts" / "repo-collaborators.conf").unlink()
    with pytest.raises(ValueError, match=r"repo-collaborators\.conf"):
        read_org_conf(meta)


def test_an_entry_with_a_bad_scope_is_refused_naming_it(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    conf = meta / "scripts" / "repo-rulesets.conf"
    conf.write_text(conf.read_text().replace("except:waybill", "but:waybill", 1))
    with pytest.raises(ValueError, match="but:waybill"):
        read_org_conf(meta)
