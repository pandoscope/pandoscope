"""``status repo`` against the fakes (#77): it never changes anything."""

from __future__ import annotations

from pathlib import Path

from pandoscope.org.forge import run as local_git
from pandoscope.org.member import resolve, uncommitted
from pandoscope.org.records import AS_OF_SNAPSHOT, UNKNOWN, VERIFIED
from pandoscope.org.status import Report, status_repo

from .forgefake import FakeForge, ForgeExec
from .metafixture import commit_all, git, make_meta
from .test_apply import NOW, Run


def status(meta: Path, forge: FakeForge, tmp_path: Path) -> tuple[Report, ForgeExec]:
    fake_exec = ForgeExec(forge)
    report = status_repo(
        resolve("lean", str(meta)),
        run=forge,
        git=local_git,
        exec_=fake_exec,
        template_ref="v5.1.0",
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
