"""The reconcile of a member repo with its org's own settings files (#77)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.org.orgconf import read_org_conf
from pandoscope.org.ownreconcile import (
    needs,
    own_conf,
    reconcile_own,
    reconcile_step,
    undeclared_traits,
)
from pandoscope.org.plan import Repo

from .metafixture import make_meta
from .test_reconcile import FakeExec

LEAN = Repo("lean", "A trial project.", {"agentic_subtemplate": "template"})


def test_the_scripts_run_with_their_own_confs_narrowed_to_the_repo(
    tmp_path: Path,
) -> None:
    meta = make_meta(tmp_path)
    fake = FakeExec()

    reconcile_own("o", LEAN, meta, dry_run=False, exec_=fake)

    assert fake.scripts() == [
        "sync-gh-repo-settings.sh",
        "sync-gh-repo-rulesets.sh",
        "sync-gh-actions-credentials.sh",
        "sync-gh-repo-collaborators.sh",
    ]
    assert all(env == {"SYNC_REPOS": "only:lean"} for _, env in fake.calls)
    assert all(cmd[1].startswith(str(meta / "scripts")) for cmd, _ in fake.calls)


def test_nothing_is_written_into_the_secrets_dir(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    before = sorted(path.name for path in (meta / ".secrets").iterdir())
    reconcile_own("o", LEAN, meta, dry_run=False, exec_=FakeExec())
    assert sorted(path.name for path in (meta / ".secrets").iterdir()) == before


def test_an_existing_secret_is_never_forced(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    fake = FakeExec()
    reconcile_own("o", LEAN, meta, dry_run=False, exec_=fake)
    reconcile_own("o", LEAN, meta, dry_run=True, exec_=fake)
    assert not any("--force" in cmd for cmd, _ in fake.calls)
    assert [cmd[2:] for cmd, _ in fake.calls[4:]] == [["--dry-run"]] * 4


def test_a_meta_that_cannot_narrow_is_refused_before_any_script(
    tmp_path: Path,
) -> None:
    meta = make_meta(tmp_path)
    (meta / "scripts" / "lib" / "scope.sh").write_text("\n")
    fake = FakeExec()
    with pytest.raises(ValueError, match="SYNC_REPOS_CONTRACT=1"):
        reconcile_own("o", LEAN, meta, dry_run=True, exec_=fake)
    assert fake.calls == []


def test_confs_of_another_org_are_refused(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    with pytest.raises(ValueError, match="other"):
        own_conf(meta, "other")


def test_direct_pushes_the_confs_do_not_declare_are_manual(tmp_path: Path) -> None:
    conf = read_org_conf(make_meta(tmp_path))
    direct = Repo("lean", "p", direct_pushes=True)

    lines = undeclared_traits(conf, direct)

    assert lines == [
        "MANUAL lean takes direct pushes, but repo-rulesets.conf"
        ' scopes "protect-main.json|except:waybill" over it;'
        " add lean to that entry's except: list",
        "MANUAL lean takes direct pushes, but repo-rulesets.conf"
        ' scopes "require-ci-ok.json|except:waybill" over it;'
        " add lean to that entry's except: list",
        "MANUAL lean takes direct pushes, but actions-credentials.conf"
        ' scopes "var|BOT_MERGE_ENABLED|except:waybill|true" over it;'
        " add lean to that entry's except: list",
    ]
    assert undeclared_traits(conf, LEAN) == []
    assert undeclared_traits(conf, Repo("waybill", "p", direct_pushes=True)) == []


def test_a_trait_line_makes_a_converged_step_manual_not_drift(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    conf = read_org_conf(meta)
    step = reconcile_step("o", meta, conf, dry_run=True, exec_=FakeExec())

    report = step(Repo("lean", "p", direct_pushes=True))

    assert report.state == "MANUAL"
    assert report.lines[0].startswith("MANUAL lean takes direct pushes")
    assert step(LEAN).state == "converged"


def test_an_absent_repo_needs_the_secret_files_its_confs_read(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    conf = read_org_conf(meta)
    assert needs(meta, conf)(LEAN) == [
        f"needs {meta / '.secrets' / 'LABELS_TOKEN'}: present"
    ]
    (meta / ".secrets" / "LABELS_TOKEN").unlink()
    assert needs(meta, conf)(LEAN) == [
        f"needs {meta / '.secrets' / 'LABELS_TOKEN'}: missing"
    ]
