"""Which reconcilers a config runs (#96): pandoscope's own, or the config's scripts."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from pandoscope.org.forge import run as local_git
from pandoscope.org.member import resolve
from pandoscope.org.reconcilers import config_org, member_conf, member_reconcilers
from pandoscope.org.status import status_repo
from pandoscope.org.syncdecl import OWN_SETTINGS

from .forgefake import LiveRepo
from .metafixture import ORG_YML, commit_all, make_meta
from .orgfake import ORG_SECTION, OrgForge
from .test_apply import NOW

WITH_SECTION = ORG_YML.replace("repos:\n", ORG_SECTION + "repos:\n")


def no_scripts(cmd: list[str], env: dict[str, str]) -> tuple[int, str]:
    """A config with an org section runs no script."""
    raise AssertionError(f"ran {cmd}")


def own(tmp_path: Path) -> Path:
    """A config of org ``o`` with its org section and no scripts or confs."""
    meta = make_meta(tmp_path, WITH_SECTION)
    shutil.rmtree(meta / "scripts")
    commit_all(meta, "chore: pandoscope reconciles org o")
    return meta


def test_an_org_section_makes_pandoscope_reconcile_without_scripts(
    tmp_path: Path,
) -> None:
    member = resolve("lean", str(own(tmp_path)))

    conf = member_conf(member)

    assert conf.org == "o"
    assert {rule.conf for rule in conf.rules if rule.kind == "setting"} == {
        OWN_SETTINGS
    }
    reconcilers = member_reconcilers(member, OrgForge(), no_scripts)
    assert reconcilers.conf == conf


def test_without_an_org_section_the_configs_own_scripts_run(tmp_path: Path) -> None:
    member = resolve("lean", str(make_meta(tmp_path)))

    conf = member_conf(member)

    assert {rule.conf for rule in conf.rules if rule.kind == "setting"} == {
        "repo-settings.conf"
    }


def test_own_scripts_that_cannot_narrow_are_still_refused(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    (meta / "scripts" / "lib" / "scope.sh").write_text("SYNC_REPOS_CONTRACT=1\n")

    with pytest.raises(ValueError, match="SYNC_REPOS_CONTRACT=2"):
        member_reconcilers(resolve("lean", str(meta)), OrgForge(), no_scripts)


def test_status_repo_of_a_config_with_an_org_section_reads_live_itself(
    tmp_path: Path,
) -> None:
    meta = own(tmp_path)
    forge = OrgForge()
    forge.repos["lean"] = LiveRepo("lean", True, "A trial project.", ["main"])
    forge.hold_stamp("lean")

    report = status_repo(
        resolve("lean", str(meta)),
        run=forge,
        git=local_git,
        exec_=no_scripts,
        workdir=tmp_path / "status",
        now=lambda: NOW,
    )

    texts = [record.text for record in report.records]
    assert "settings: DRIFT   lean has_wiki: true, declared false (would fix)" in texts
    assert forge.writes() == []


def test_the_org_of_a_config_comes_from_its_org_file_else_its_confs(
    tmp_path: Path,
) -> None:
    assert config_org(own(tmp_path / "a")) == "o"
    meta = make_meta(tmp_path / "b", None)
    assert config_org(meta) == "o"
