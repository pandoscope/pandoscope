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
from pandoscope.org.reconcile import Outcome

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
    with pytest.raises(ValueError, match="SYNC_REPOS_CONTRACT=2"):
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
    fake = FakeExec()

    def reconcile(repo: Repo, dry_run: bool) -> list[Outcome]:
        return reconcile_own("o", repo, meta, dry_run=dry_run, exec_=fake)

    step = reconcile_step("o", conf, reconcile, dry_run=True)

    report = step(Repo("lean", "p", direct_pushes=True))

    assert report.state == "MANUAL"
    assert report.lines[0].startswith("MANUAL lean takes direct pushes")
    assert step(LEAN).state == "converged"


def test_an_absent_repo_needs_the_secret_files_its_confs_read(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    conf = read_org_conf(meta)
    secret_lines = [
        line for line in needs(meta, conf)(LEAN) if line.startswith("needs ")
    ]
    assert secret_lines == [f"needs {meta / '.secrets' / 'LABELS_TOKEN'}: present"]
    (meta / ".secrets" / "LABELS_TOKEN").unlink()
    assert f"needs {meta / '.secrets' / 'LABELS_TOKEN'}: missing" in needs(meta, conf)(
        LEAN
    )


def test_an_absent_repo_s_reconcile_names_what_it_will_set_with_its_source(
    tmp_path: Path,
) -> None:
    """Section 5 of the #86 review: 'would reconcile' names what will be set."""
    meta = make_meta(tmp_path)
    conf = read_org_conf(meta)

    lines = needs(meta, conf)(LEAN)
    no_rulesets = needs(meta, conf, lambda repo: False)(LEAN)

    assert (
        'will set setting has_wiki = false (repo-settings.conf: "has_wiki|false|all")'
        in lines
    )
    assert (
        "will place protection rule protect-main (repo-rulesets.conf:"
        ' "protect-main.json|except:waybill")'
    ) in lines
    assert not [line for line in no_rulesets if "protection rule" in line]


def test_a_setting_the_plan_does_not_apply_is_a_note_in_the_plan(
    tmp_path: Path,
) -> None:
    """Finding 2 of the trial of #86: auto-merge on a private repo under Free."""
    meta = make_meta(tmp_path)
    settings = meta / "scripts" / "repo-settings.conf"
    settings.write_text(
        settings.read_text().replace(
            '"has_wiki|false|all"',
            '"has_wiki|false|all"\n    "allow_auto_merge|true|all"',
        )
    )
    conf = read_org_conf(meta)

    held = needs(meta, conf)(LEAN)
    free = needs(meta, conf, lambda repo: False)(LEAN)

    source = '(repo-settings.conf: "allow_auto_merge|true|all")'
    assert f"will set setting allow_auto_merge = true {source}" in held
    assert (
        f"NOTE setting allow_auto_merge = true {source} is not applied:"
        " o's plan holds no auto-merge on a private repository; a limit of the plan"
    ) in free
