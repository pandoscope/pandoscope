"""
``apply repo`` end to end against the fakes (#77).

The repository is a new private member repository of an org on GitHub Free.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from pandoscope.org.apply import Confirm, apply_repo
from pandoscope.org.forge import run as local_git
from pandoscope.org.member import resolve, uncommitted
from pandoscope.org.records import Record
from pandoscope.org.seed import ANSWERS_FILE

from .forgefake import FakeForge, ForgeExec, LiveRepo
from .metafixture import commit_all, git, make_meta

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
V510 = "ab" * 20


def stamp_answers(directory: str, data: object = None, **_: object) -> None:
    Path(directory).mkdir(parents=True, exist_ok=True)
    (Path(directory) / ANSWERS_FILE).write_text("_commit: v5.1.0\n")


class Run:
    """One apply: what it showed, and its exit code."""

    def __init__(
        self,
        meta: Path,
        forge: FakeForge,
        workdir: Path,
        confirm: Confirm | None = lambda: True,
        dry_out: dict[str, str] | None = None,
    ) -> None:
        self.shown: list[tuple[str, list[Record]]] = []
        self.exec = ForgeExec(forge)
        self.exec.dry_out = dry_out or {}
        self.code = apply_repo(
            resolve("lean", str(meta)),
            run=forge,
            git=local_git,
            exec_=self.exec,
            stamp=stamp_answers,
            template_ref="v5.1.0",
            workdir=workdir,
            confirm=confirm,
            now=lambda: NOW,
            show=lambda head, records: self.shown.append((head, records)),
        )

    def heads(self) -> list[str]:
        return [head for head, _ in self.shown]

    def records(self) -> list[Record]:
        return [record for _, records in self.shown for record in records]

    def states(self) -> list[tuple[str, str]]:
        return [(record.what, record.state) for record in self.records()]


def snapshot_of(meta: Path) -> dict[str, object]:
    data = yaml.safe_load((meta / "snapshot" / "lean.yml").read_text())
    assert isinstance(data, dict)
    return data


def test_without_a_terminal_apply_shows_the_plan_and_stops(tmp_path: Path) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()

    run = Run(meta, forge, tmp_path / "w", confirm=None)

    assert run.code == 1
    head = git(meta, "rev-parse", "HEAD")
    assert f"o/lean: member of o; applies config {head}" in run.heads()[0]
    assert ("o/lean exists", "CHANGE") in run.states()
    stamp = next(r for r in run.records() if r.what == "o/lean first commit")
    assert stamp.state == "CHANGE"
    assert f"at v5.1.0, commit {V510}" in stamp.text
    last = run.records()[-1]
    assert last.state == "APPROVAL"
    assert "terminal" in last.text
    assert forge.writes() == []
    assert all("--dry-run" in cmd for cmd, _ in run.exec.calls)
    assert not (meta / "snapshot").exists()


def test_a_declined_plan_changes_nothing(tmp_path: Path) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    run = Run(meta, forge, tmp_path / "w", confirm=lambda: False)
    assert run.code == 1
    assert run.records()[-1].state == "APPROVAL"
    assert forge.writes() == []


def test_an_approved_apply_creates_stamps_reconciles_checks_and_snapshots(
    tmp_path: Path,
) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    config = git(meta, "rev-parse", "HEAD")

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 0, run.states()
    assert forge.repos["lean"].private
    assert forge.repos["lean"].branches == ["main"]
    assert ("o/lean exists", "DONE") in run.states()
    assert ("o/lean first commit", "DONE") in run.states()
    assert ("o/lean check", "NOTE") in run.states()
    data = snapshot_of(meta)
    assert data["present"] is True
    assert data["variables"] == {"LABELS_SYNC_ENABLED": "true"}
    taken = data["taken"]
    assert isinstance(taken, dict)
    assert taken["by"] == "apply"
    assert taken["config"] == config
    assert taken["at"] == "2026-11-30T12:00:00Z"
    assert "exists created" in taken["steps"]
    assert "first commit stamped" in taken["steps"]
    ready = run.records()[-1]
    assert ready.state == "INFO"
    assert f"git -C {meta} add snapshot/lean.yml" in ready.text
    message = Path(ready.text.split("commit -F ")[1].strip())
    assert message.read_text().startswith("chore(snapshot): o/lean after apply")
    assert uncommitted(meta, local_git) == ["?? snapshot/"]


def test_a_rerun_after_a_failed_stamp_resumes(tmp_path: Path) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.hooks_fail = True

    first = Run(meta, forge, tmp_path / "w1")

    assert first.code == 1
    assert ("o/lean first commit", "FAILED") in first.states()
    taken = snapshot_of(meta)["taken"]
    assert isinstance(taken, dict)
    assert taken["steps"] == ["exists created", "first commit FAILED"]
    assert snapshot_of(meta)["present"] is True
    commit_all(meta, "chore(snapshot): o/lean after a failed apply")
    forge.hooks_fail = False

    second = Run(meta, forge, tmp_path / "w2")

    assert second.code == 0, second.states()
    assert ("o/lean exists", "OK") in second.states()
    assert ("o/lean first commit", "DONE") in second.states()
    creates = [cmd for cmd in forge.calls if cmd[:3] == ("gh", "repo", "create")]
    assert len(creates) == 1
    assert "is not on the default branch origin/main" in second.heads()[0]


def applied(tmp_path: Path) -> tuple[Path, FakeForge]:
    """A config whose committed snapshot an approved apply of lean wrote."""
    meta, forge = make_meta(tmp_path), FakeForge()
    assert Run(meta, forge, tmp_path / "w0").code == 0
    commit_all(meta, "chore(snapshot): o/lean after apply")
    return meta, forge


def test_drift_in_what_the_run_writes_refuses_and_updates_the_snapshot(
    tmp_path: Path,
) -> None:
    meta, forge = applied(tmp_path)
    forge.repos["lean"].variables["LABELS_SYNC_ENABLED"] = "false"
    writes = len(forge.writes())

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 1
    drift = next(r for r in run.records() if r.state == "DRIFT")
    assert drift.what == "o/lean variables LABELS_SYNC_ENABLED"
    assert (drift.desired, drift.observed) == ("true", "false")
    assert len(forge.writes()) == writes
    assert all("--dry-run" in cmd for cmd, _ in run.exec.calls)
    assert snapshot_of(meta)["variables"] == {"LABELS_SYNC_ENABLED": "false"}
    taken = snapshot_of(meta)["taken"]
    assert isinstance(taken, dict)
    assert taken["by"] == "refusal"
    assert uncommitted(meta, local_git) == [" M snapshot/lean.yml"]


def test_drift_in_what_config_does_not_manage_is_a_note(tmp_path: Path) -> None:
    meta, forge = applied(tmp_path)
    forge.repos["lean"].variables["EXTRA"] = "1"

    run = Run(meta, forge, tmp_path / "w", confirm=None)

    assert ("o/lean variables EXTRA", "NOTE") in run.states()
    assert "DRIFT" not in [state for _, state in run.states()]
    assert run.code == 0, run.states()


def test_a_repo_created_outside_the_tool_is_drift(tmp_path: Path) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.repos["lean"] = LiveRepo("lean", True, "A trial project.", ["main"])

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 1
    drift = next(r for r in run.records() if r.state == "DRIFT")
    assert "created outside the tool" in drift.text
    assert forge.writes() == []
    assert snapshot_of(meta)["present"] is True


def test_uncommitted_config_is_refused_before_any_forge_call(tmp_path: Path) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    member = resolve("lean", str(meta))
    (meta / "org.yml").write_text((meta / "org.yml").read_text() + "\n")
    with pytest.raises(ValueError, match="uncommitted"):
        apply_repo(
            member,
            run=forge,
            git=local_git,
            exec_=ForgeExec(forge),
            stamp=stamp_answers,
            template_ref="v5.1.0",
            workdir=tmp_path / "w",
            confirm=lambda: True,
            now=lambda: NOW,
            show=lambda head, records: None,
        )
    assert forge.calls == []


def test_the_plan_marks_each_deletion_apart_from_the_other_changes(
    tmp_path: Path,
) -> None:
    """Second-round ruling 11: the owner sees which lines delete before approving."""
    meta, forge = applied(tmp_path)
    deletes = (
        "DRIFT   lean ruleset 'old': outside the ruleset's scope 'only:meta'"
        " (would fix)\n"
    )
    changes = "DRIFT   lean has_wiki: true, declared false (would fix)\n"
    dry_out = {
        "sync-gh-repo-rulesets.sh": deletes,
        "sync-gh-repo-settings.sh": changes,
    }

    run = Run(meta, forge, tmp_path / "w", confirm=None, dry_out=dry_out)

    plan = dict(run.shown)["plan"]
    lines = [(record.state, record.text) for record in plan]
    assert ("DELETE", f"rulesets: {deletes.strip()}") in lines
    assert ("CHANGE", f"settings: {changes.strip()}") in lines
    assert run.records()[-1].state == "APPROVAL"
    assert run.code == 1
