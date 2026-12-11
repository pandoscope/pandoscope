"""``status repo`` against the fakes (#77): it never changes anything."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.org.forge import run as local_git
from pandoscope.org.member import resolve, uncommitted
from pandoscope.org.records import AS_OF_SNAPSHOT, NOT_VERIFIED, UNKNOWN, VERIFIED
from pandoscope.org.status import Report, status_repo

from .forgefake import CANNOT_READ, FakeForge, ForgeExec
from .metafixture import commit_all, git, make_meta
from .test_apply import NOW, Run


def status(
    meta: Path, forge: FakeForge, tmp_path: Path, refused: set[str] | None = None
) -> tuple[Report, ForgeExec]:
    fake_exec = ForgeExec(forge)
    fake_exec.refused = refused or set()
    report = status_repo(
        resolve("lean", str(meta)),
        run=forge,
        git=local_git,
        exec_=fake_exec,
        workdir=tmp_path / "status",
        now=lambda: NOW,
    )
    return report, fake_exec


def applied(tmp_path: Path) -> tuple[Path, FakeForge, str]:
    meta, forge = make_meta(tmp_path), FakeForge()
    assert Run(meta, forge, tmp_path / "w0").code == 0
    return meta, forge, commit_all(meta, "chore(snapshot): o/lean after apply")


def test_an_absent_repo_says_so_then_what_apply_would_do(tmp_path: Path) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()

    report, fake_exec = status(meta, forge, tmp_path)

    assert report.code == 1
    assert report.grade == VERIFIED
    assert report.head.startswith("o/lean: member of o; config ")
    assert report.head.endswith("grade: verified")
    first = report.records[0]
    assert first.text == (
        "absent in the snapshot; not visible to principal"
        " (absent, or private and unreadable); config declares it"
    )
    steps = [r.what for r in report.records[1:] if r.state == "CHANGE"]
    assert steps[:3] == ["o/lean exists", "o/lean first commit", "o/lean reconcile"]
    assert forge.writes() == []
    assert fake_exec.calls == []
    assert uncommitted(meta, local_git) == []


def test_after_an_apply_status_is_verified_and_equal(tmp_path: Path) -> None:
    meta, forge, _ = applied(tmp_path)
    writes = len(forge.writes())

    report, fake_exec = status(meta, forge, tmp_path)

    assert report.grade == VERIFIED
    assert report.code == 0, [(r.what, r.state) for r in report.records]
    assert all("--dry-run" in cmd for cmd, _ in fake_exec.calls)
    assert len(fake_exec.calls) == 4
    assert len(forge.writes()) == writes
    assert uncommitted(meta, local_git) == []


def test_live_drift_is_drift_where_apply_writes_and_a_note_elsewhere(
    tmp_path: Path,
) -> None:
    meta, forge, _ = applied(tmp_path)
    forge.repos["lean"].variables["LABELS_SYNC_ENABLED"] = "false"
    forge.repos["lean"].variables["EXTRA"] = "1"

    report, _ = status(meta, forge, tmp_path)

    states = {(r.what, r.state) for r in report.records}
    assert ("o/lean variables LABELS_SYNC_ENABLED", "DRIFT") in states
    assert ("o/lean variables EXTRA", "NOTE") in states
    assert report.code == 1
    assert uncommitted(meta, local_git) == []


def test_without_live_status_is_as_of_the_snapshot_and_exits_3(tmp_path: Path) -> None:
    meta, forge, snapshot_commit = applied(tmp_path)
    forge.offline = True

    report, fake_exec = status(meta, forge, tmp_path)

    assert report.grade == AS_OF_SNAPSHOT
    assert f"snapshot {snapshot_commit}" in report.head
    assert "taken 2026-11-30T12:00:00Z" in report.head
    assert report.head.endswith("grade: as of the snapshot")
    assert report.code == 3
    assert fake_exec.calls == []
    assert {r.grade for r in report.records} == {AS_OF_SNAPSHOT}


def test_without_live_and_without_a_snapshot_status_is_unknown(tmp_path: Path) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.offline = True

    report, _ = status(meta, forge, tmp_path)

    assert report.grade == UNKNOWN
    assert report.code == 3
    assert any("no snapshot" in r.text for r in report.records)


def test_config_changed_since_the_apply_makes_it_unknown(tmp_path: Path) -> None:
    meta, forge, _ = applied(tmp_path)
    org_yml = meta / "org.yml"
    org_yml.write_text(org_yml.read_text().replace("A trial", "The trial"))
    commit_all(meta, "chore: reword lean")
    forge.offline = True

    report, _ = status(meta, forge, tmp_path)

    assert report.grade == UNKNOWN
    assert report.code == 3
    assert any("config changed since" in r.text for r in report.records)
    assert git(meta, "status", "--porcelain") == ""


def test_a_secret_is_a_note_of_its_existence_and_update_time(tmp_path: Path) -> None:
    """A secret's value can never be checked; status says how far it got (ruling 5)."""
    meta, forge, _ = applied(tmp_path)

    report, _ = status(meta, forge, tmp_path)

    note = next(r for r in report.records if r.what == "o/lean secrets LABELS_TOKEN")
    assert note.state == "NOTE"
    updated = forge.repos["lean"].secrets["LABELS_TOKEN"]
    assert f"exists, updated {updated}" in note.text
    assert "value" in note.text
    assert report.code == 0


def test_sections_the_caller_may_not_read_make_the_report_not_verified(
    tmp_path: Path,
) -> None:
    """Ruling 1 of #75 (2026-11-30): the review's first probe, an account with write."""
    meta, forge, _ = applied(tmp_path)
    forge.refused = {"hooks", "actions/permissions"}

    report, _ = status(meta, forge, tmp_path)

    assert report.grade == NOT_VERIFIED
    assert report.head.endswith(
        "; not read: webhooks, actions_permissions; grade: not verified"
    )
    unread = [r for r in report.records if r.state == "UNREAD"]
    assert [r.what for r in unread] == [
        "o/lean webhooks",
        "o/lean actions_permissions",
    ]
    assert {(r.grade, r.who) for r in unread} == {(UNKNOWN, "nobody")}
    assert "Must have admin rights" in unread[0].text
    assert not [r for r in report.records if r.state == "NOTE" and "hooks" in r.what]
    assert report.code == 3


def test_a_reconciler_that_could_not_read_is_unread_and_the_check_still_runs(
    tmp_path: Path,
) -> None:
    """The review's second probe: the credentials reconciler cannot read org vars."""
    meta, forge, _ = applied(tmp_path)

    report, _ = status(
        meta, forge, tmp_path, refused={"sync-gh-actions-credentials.sh"}
    )

    assert report.grade == NOT_VERIFIED
    assert "not read: the credentials reconciler" in report.head
    assert "FAILED" not in [r.state for r in report.records]
    reconcile = [
        r for r in report.records if r.what == "o/lean reconcile" and r.state != "OK"
    ]
    assert {r.state for r in reconcile} == {"UNREAD"}
    assert {r.who for r in reconcile} == {"nobody"}
    assert any(CANNOT_READ.removeprefix("error: ") in r.text for r in reconcile)
    assert ("o/lean check", "OK") in [(r.what, r.state) for r in report.records]
    assert report.code == 3


def test_a_difference_in_what_was_read_still_exits_1(tmp_path: Path) -> None:
    meta, forge, _ = applied(tmp_path)
    forge.refused = {"hooks"}
    forge.repos["lean"].variables["LABELS_SYNC_ENABLED"] = "false"

    report, _ = status(meta, forge, tmp_path)

    assert report.grade == NOT_VERIFIED
    assert ("o/lean variables LABELS_SYNC_ENABLED", "DRIFT") in [
        (r.what, r.state) for r in report.records
    ]
    assert report.code == 1


def test_the_plan_s_limit_on_rulesets_is_no_refused_read(tmp_path: Path) -> None:
    """A private repository under GitHub Free holds no rulesets: nothing went unread."""
    meta, forge, _ = applied(tmp_path)

    report, _ = status(meta, forge, tmp_path)

    assert report.grade == VERIFIED
    assert "UNREAD" not in [r.state for r in report.records]


def test_an_entry_not_committed_yet_is_named_in_the_first_line(tmp_path: Path) -> None:
    """The config commit named would not hold the entry (#86 review, section 3.2)."""
    meta, forge = make_meta(tmp_path), FakeForge()
    org_yml = meta / "org.yml"
    org_yml.write_text(org_yml.read_text().replace("A trial", "The trial"))

    report, _ = status(meta, forge, tmp_path)

    commit = git(meta, "rev-parse", "HEAD")
    assert report.head.startswith(
        f"o/lean: member of o; config {commit} of {meta},"
        " with the entry in org.yml not committed yet;"
    )


def test_a_committed_entry_is_not_said_to_be_uncommitted(tmp_path: Path) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    org_yml = meta / "org.yml"
    org_yml.write_text(org_yml.read_text().replace("Orders.", "The orders."))

    report, _ = status(meta, forge, tmp_path)

    assert "not committed" not in report.head


def test_rulesets_a_free_plan_cannot_hold_are_a_note_from_the_start(
    tmp_path: Path,
) -> None:
    """Not a requirement that will fail, but a limit of the plan (section 3.3)."""
    meta, forge = make_meta(tmp_path), FakeForge()

    report, _ = status(meta, forge, tmp_path)

    texts = [r.text for r in report.records if r.what == "o/lean check"]
    assert not [text for text in texts if "has ruleset" in text]
    note = next(r for r in report.records if r.state == "NOTE" and "ruleset" in r.text)
    assert note.what == "o/lean check"
    assert "protect-main" in note.text
    assert "a limit of the plan" in note.text


@pytest.mark.parametrize("plan", ["team", None])
def test_rulesets_are_still_a_point_to_check_where_the_plan_may_hold_them(
    tmp_path: Path, plan: str | None
) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.plan = plan

    report, _ = status(meta, forge, tmp_path)

    texts = [r.text for r in report.records if r.what == "o/lean check"]
    assert "will check: o/lean has ruleset protect-main" in texts


@pytest.mark.xfail(strict=True, reason="red: #137 finding 3")
def test_the_absent_repository_is_said_once_and_the_reconcile_names_what_it_sets(
    tmp_path: Path,
) -> None:
    """Section 5 of the #86 review: one line for the absent repository."""
    meta, forge = make_meta(tmp_path), FakeForge()

    report, _ = status(meta, forge, tmp_path)

    unseen = [r for r in report.records if "not visible" in r.text]
    assert unseen == [report.records[0]]
    exists = next(r for r in report.records if r.what == "o/lean exists")
    assert exists.text == "would create"
    reconcile = [r for r in report.records if r.what == "o/lean reconcile"]
    assert reconcile[0].text == "would set up to 2 settings, 2 variables and 1 secret"
    texts = [r.text for r in reconcile]
    assert (
        "will set variable LABELS_SYNC_ENABLED = true (actions-credentials.conf:"
        ' "var|LABELS_SYNC_ENABLED|all|true")'
    ) in texts
    assert not [text for text in texts if "protection rule" in text]


@pytest.mark.xfail(strict=True, reason="red: #137 finding 3")
def test_the_reconcile_names_the_rulesets_it_places_where_the_plan_holds_them(
    tmp_path: Path,
) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.plan = "team"

    report, _ = status(meta, forge, tmp_path)

    reconcile = [r for r in report.records if r.what == "o/lean reconcile"]
    assert reconcile[0].text == (
        "would set up to 2 settings, 2 variables, 1 secret and 3 protection rules"
    )
    assert (
        "will place protection rule protect-main (repo-rulesets.conf:"
        ' "protect-main.json|except:waybill")'
    ) in [r.text for r in reconcile]


def test_status_says_when_the_working_tree_holds_a_newer_snapshot(
    tmp_path: Path,
) -> None:
    """Ruling 2 of #75: until it is committed, status compares the committed one."""
    meta, forge = make_meta(tmp_path), FakeForge()
    assert Run(meta, forge, tmp_path / "w0").code == 0

    report, _ = status(meta, forge, tmp_path)

    note = next(r for r in report.records if r.what == "o/lean snapshot")
    assert note.state == "INFO"
    assert note.text.startswith(
        "the working tree holds a snapshot newer than the committed one,"
        " taken 2026-11-30T12:00:00Z by apply"
    )


def test_a_push_credential_without_the_workflow_scope_is_manual_for_the_owner(
    tmp_path: Path,
) -> None:
    """Finding 1 of the trial of #86: the stamp push was refused after the create."""
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.scopes = ["repo", "read:org"]

    report, _ = status(meta, forge, tmp_path)

    assert report.code == 1
    manual = [r for r in report.records if r.state == "MANUAL"]
    assert [r.what for r in manual] == ["o/lean first commit", "o/lean first commit"]
    assert "gh auth refresh -h github.com -s workflow" in manual[1].text
    assert "workflow scope" in manual[1].text
    assert all(r.who == "owner" for r in manual)
    assert forge.writes() == []


def test_auto_merge_the_free_plan_never_applies_is_a_note_in_status(
    tmp_path: Path,
) -> None:
    """Finding 2 of the trial of #86: every later status showed DRIFT, exit 1."""
    meta, forge, _ = applied(tmp_path)
    fake_exec = ForgeExec(forge)
    fake_exec.dry_out = {
        "sync-gh-repo-settings.sh": (
            "DRIFT   lean allow_auto_merge: false, declared true (would fix)\n"
        )
    }

    report = status_repo(
        resolve("lean", str(meta)),
        run=forge,
        git=local_git,
        exec_=fake_exec,
        workdir=tmp_path / "status",
        now=lambda: NOW,
    )

    auto = [r for r in report.records if r.text.startswith("settings: ")]
    assert [r.state for r in auto] == ["NOTE"]
    assert "o's plan holds no auto-merge on a private repository" in auto[0].text
    assert report.code == 0, [(r.what, r.state, r.text) for r in report.records]


UNREAD_LINE = (
    "UNREAD app o-release-bot: this token cannot list the installation's"
    " repositories (HTTP 403)"
)


def test_a_reconciler_s_unread_line_is_unread_graded_unknown_naming_nobody(
    tmp_path: Path,
) -> None:
    """Finding 5 of the trial of #86: a refused read came out as MANUAL."""
    meta, forge, _ = applied(tmp_path)
    fake_exec = ForgeExec(forge)
    fake_exec.dry_out = {"sync-gh-actions-credentials.sh": f"{UNREAD_LINE}\n"}

    report = status_repo(
        resolve("lean", str(meta)),
        run=forge,
        git=local_git,
        exec_=fake_exec,
        workdir=tmp_path / "status",
        now=lambda: NOW,
    )

    unread = next(r for r in report.records if r.text.endswith(UNREAD_LINE))
    assert unread.state == "UNREAD"
    assert unread.grade == UNKNOWN
    assert unread.who == "nobody"
    assert not any(r.state == "MANUAL" for r in report.records)
    assert report.grade == NOT_VERIFIED
    assert "not read: the credentials reconciler (app o-release-bot" in report.head
    assert report.code == 3, [(r.what, r.state, r.text) for r in report.records]


def test_a_meta_without_the_unread_contract_is_refused_before_any_forge_call(
    tmp_path: Path,
) -> None:
    """Finding 5 of the trial of #86: the tool requires the raised marker."""
    meta, forge = make_meta(tmp_path), FakeForge()
    (meta / "scripts" / "lib" / "scope.sh").write_text("SYNC_REPOS_CONTRACT=1\n")
    commit_all(meta, "chore: a meta before meta#223")

    with pytest.raises(ValueError, match="SYNC_REPOS_CONTRACT=2"):
        status(meta, forge, tmp_path)
    with pytest.raises(ValueError, match="SYNC_REPOS_CONTRACT=2"):
        Run(meta, forge, tmp_path / "w", pull=False)
    assert forge.calls == []


def test_the_plan_has_a_collaborators_line_when_there_is_nothing_to_change(
    tmp_path: Path,
) -> None:
    """Finding 10 (a) of the trial of #86."""
    meta, forge, _ = applied(tmp_path)

    report, _ = status(meta, forge, tmp_path)

    lines = [r for r in report.records if r.text.startswith("collaborators: ")]
    assert [r.state for r in lines] == ["OK"]
    assert lines[0].what == "o/lean reconcile"
    assert lines[0].text.startswith("collaborators: OK nothing to change")
    assert report.code == 0


def test_for_an_owner_of_the_org_an_unseen_repository_is_absent(
    tmp_path: Path,
) -> None:
    """Finding 10 (b) of the trial of #86: no 'or private and unreadable' hedge."""
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.members["principal"] = "admin"

    report, _ = status(meta, forge, tmp_path)

    assert report.records[0].text == (
        "absent in the snapshot; not visible to principal"
        " (absent: an owner of o sees every repository of it); config declares it"
    )
    assert not any("unreadable" in r.text for r in report.records)
