"""A member repository and its config checkout (#77)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.org import forge
from pandoscope.org.member import config_commit, resolve, uncommitted

from .metafixture import commit_all, git, make_meta
from .test_repo_entry import ENTRY


def test_a_member_is_its_entry_in_the_org_file_of_the_config(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)

    member = resolve("lean", str(meta))

    assert member.org == "o"
    assert member.full == "o/lean"
    assert member.repo.purpose == "A trial project."
    assert member.agent == "helper-bot"
    assert member.meta == meta
    assert [repo.name for repo in member.plan] == ["meta", "waybill", "lean"]


def test_a_standalone_repo_mode_file_is_refused_naming_its_ticket(
    tmp_path: Path,
) -> None:
    path = tmp_path / "pandoscope.yml"
    path.write_text(ENTRY)
    with pytest.raises(ValueError, match="pandoscope/pandoscope#79"):
        resolve(str(path), None)


def test_without_a_config_checkout_the_member_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="--meta"):
        resolve("lean", None)


def test_a_config_without_an_org_file_asks_for_init(tmp_path: Path) -> None:
    meta = make_meta(tmp_path, org_yml=None)
    with pytest.raises(ValueError, match="pandoscope init repo"):
        resolve("lean", str(meta))


def test_a_repo_the_org_file_does_not_list_asks_for_init(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    with pytest.raises(ValueError, match="pandoscope init repo"):
        resolve("other", str(meta))


def test_an_org_file_without_an_agent_is_refused(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    org_yml = meta / "org.yml"
    org_yml.write_text(org_yml.read_text().replace("agent: helper-bot\n", ""))
    with pytest.raises(ValueError, match="agent"):
        resolve("lean", str(meta))


def test_a_clean_checkout_has_nothing_uncommitted(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    assert uncommitted(meta, forge.run) == []
    (meta / "org.yml").write_text("changed\n")
    assert uncommitted(meta, forge.run) == [" M org.yml"]


def test_the_config_commit_is_head_and_says_if_it_is_on_the_default_branch(
    tmp_path: Path,
) -> None:
    meta = make_meta(tmp_path)
    head = git(meta, "rev-parse", "HEAD")

    on_main = config_commit(meta, forge.run)

    assert on_main.sha == head
    assert on_main.default_branch == "origin/main"
    assert on_main.on_default
    git(meta, "checkout", "-q", "-b", "entry")
    (meta / "note").write_text("x\n")
    ahead = commit_all(meta, "chore: ahead")
    off = config_commit(meta, forge.run)
    assert off.sha == ahead
    assert not off.on_default


def test_a_checkout_without_origin_head_is_refused_naming_the_fix(
    tmp_path: Path,
) -> None:
    meta = make_meta(tmp_path)
    git(meta, "remote", "set-head", "origin", "--delete")
    with pytest.raises(ValueError, match="git remote set-head origin --auto"):
        config_commit(meta, forge.run)
