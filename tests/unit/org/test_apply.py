"""
``apply repo`` end to end against the fakes (#77).

The repository is a new private member repository of an org on GitHub Free.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from pandoscope.org.apply import Confirm, apply_repo
from pandoscope.org.configpull import AGGREGATE, MERGE_APPROVAL, SNAPSHOT_GATE
from pandoscope.org.forge import run as local_git
from pandoscope.org.member import resolve, uncommitted
from pandoscope.org.records import Record
from pandoscope.org.seed import ANSWERS_FILE, Stamp

from .forgefake import FakeForge, ForgeExec
from .metafixture import (
    BEFORE_APPROVAL,
    ORG_YML,
    commit_all,
    git,
    make_meta,
    open_config_pull,
)

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
V510 = "ab" * 20


def stamp_answers(
    directory: str, data: dict[str, str] | None = None, **_: object
) -> None:
    Path(directory).mkdir(parents=True, exist_ok=True)
    answers = {"_commit": "v5.1.0", **(data or {})}  # as copier records them
    (Path(directory) / ANSWERS_FILE).write_text(yaml.safe_dump(answers))
    (Path(directory) / ".pre-commit-config.yaml").write_text("repos: []\n")


class Run:
    """One apply: what it showed, and its exit code."""

    def __init__(
        self,
        meta: Path,
        forge: FakeForge,
        workdir: Path,
        confirm: Confirm | None = lambda: True,
        dry_out: dict[str, str] | None = None,
        *,
        pull: bool = True,
        force: bool = False,
        stamp: Stamp = stamp_answers,
    ) -> None:
        if pull:
            open_config_pull(meta, forge)
        self.shown: list[tuple[str, list[Record]]] = []
        self.exec = ForgeExec(forge)
        self.exec.dry_out = dry_out or {}
        self.code = apply_repo(
            resolve("lean", str(meta)),
            run=forge,
            git=local_git,
            exec_=self.exec,
            stamp=stamp,
            workdir=workdir,
            confirm=confirm,
            now=lambda: NOW,
            show=lambda head, records: self.shown.append((head, records)),
            force=force,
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
    message = Path(ready.text.split(" commit -S -F ")[1].split(" && ")[0])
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
    assert "of pull request https://github.com/o/meta/pull/1" in second.heads()[0]
    assert "default branch" not in second.heads()[0]


def stamp_nothing(directory: str, data: object = None, **_: object) -> None:
    """A stamp that leaves no answers file, as a copier run cut short does."""


def test_a_stamp_that_raises_after_the_create_is_failed_and_snapshotted(
    tmp_path: Path,
) -> None:
    """
    Finding 2 of the mythos review of #86: a FileNotFoundError left apply.

    The repository was created, and no snapshot of the run was written.
    """
    meta, forge = make_meta(tmp_path), FakeForge()

    run = Run(meta, forge, tmp_path / "w", stamp=stamp_nothing)

    assert run.code == 1
    result = dict(run.shown)["result"]
    stamp = next(r for r in result if r.what == "o/lean first commit")
    assert stamp.state == "FAILED"
    assert "FileNotFoundError" in stamp.text
    assert ANSWERS_FILE in stamp.text
    taken = snapshot_of(meta)["taken"]
    assert isinstance(taken, dict)
    assert taken["steps"] == ["exists created", "first commit FAILED"]
    assert snapshot_of(meta)["present"] is True


def applied(tmp_path: Path) -> tuple[Path, FakeForge]:
    """A config whose committed snapshot an approved apply of lean wrote."""
    meta, forge = make_meta(tmp_path), FakeForge()
    assert Run(meta, forge, tmp_path / "w0").code == 0
    commit_all(meta, "chore(snapshot): o/lean after apply")
    return meta, forge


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


PULL = "https://github.com/o/meta/pull/1"


def test_apply_runs_from_the_config_pull_request_s_branch_and_names_it_last(
    tmp_path: Path,
) -> None:
    """Ruling 2 of #75 (2026-11-30): apply before merge, once approved."""
    meta, forge = make_meta(tmp_path), FakeForge()

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 0, run.states()
    head = run.heads()[0]
    assert f"branch config-lean of pull request {PULL}" in head
    assert "not on the default branch" not in head
    last = run.records()[-1].text
    assert f"git -C {meta} push origin config-lean" in last
    assert last.endswith(
        f"then have an approver approve pull request {PULL}, and merge it"
    )


@pytest.mark.parametrize("state", ["pending", "failure"])
def test_apply_refuses_to_write_until_every_check_on_the_head_is_green(
    tmp_path: Path, state: str
) -> None:
    """The principal's fourth ruling on #75: a pending check refuses as a failed one."""
    meta, forge = make_meta(tmp_path), FakeForge()
    open_config_pull(meta, forge, checks={**BEFORE_APPROVAL, "unit": state})

    run = Run(meta, forge, tmp_path / "w", pull=False)

    assert run.code == 1
    last = run.records()[-1]
    assert last.state == "APPROVAL"
    assert f"pull request {PULL}" in last.text
    assert f"unit ({state})" in last.text
    assert "lint" not in last.text
    assert "--force" in last.text
    assert forge.writes() == []
    assert not (meta / "snapshot").exists()


def test_the_checks_that_turn_green_only_after_apply_are_left_out(
    tmp_path: Path,
) -> None:
    """Rulings 9 and 10 of #96: the snapshot gate, the merge approval and ci-ok."""
    meta, forge = make_meta(tmp_path), FakeForge()
    left_out = {SNAPSHOT_GATE: "failure", MERGE_APPROVAL: "failure"}
    open_config_pull(
        meta, forge, checks={"lint": "success", **left_out, AGGREGATE: "failure"}
    )

    run = Run(meta, forge, tmp_path / "w", pull=False)

    assert run.code == 0, run.states()
    assert not any("overridden" in record.text for record in run.records())


def test_a_head_without_a_merge_approval_check_is_not_refused(tmp_path: Path) -> None:
    """Approve last: the pull request's approval comes after apply."""
    meta, forge = make_meta(tmp_path), FakeForge()
    open_config_pull(meta, forge, checks={"lint": "success"})

    run = Run(meta, forge, tmp_path / "w", pull=False)

    assert run.code == 0, run.states()


def test_a_check_suite_in_progress_is_refused_and_named(tmp_path: Path) -> None:
    """Ruling 9 of #96: what ci-ok waited for, apply reads from the head's suites."""
    meta, forge = make_meta(tmp_path), FakeForge()
    open_config_pull(meta, forge, checks={**BEFORE_APPROVAL, AGGREGATE: "pending"})

    run = Run(meta, forge, tmp_path / "w", pull=False)

    assert run.code == 1
    last = run.records()[-1]
    assert last.state == "APPROVAL"
    assert "suite 7 of GitHub Actions (in_progress)" in last.text
    assert forge.writes() == []


@pytest.mark.parametrize("force", [False, True])
def test_a_head_without_any_check_is_refused(tmp_path: Path, force: bool) -> None:
    """Nothing has tested the config; --force overrides red checks, not missing ones."""
    meta, forge = make_meta(tmp_path), FakeForge()
    open_config_pull(meta, forge, checks={})

    run = Run(meta, forge, tmp_path / "w", pull=False, force=force)

    assert run.code == 1
    assert run.records()[-1].state == "APPROVAL"
    assert "no check" in run.records()[-1].text
    assert forge.writes() == []


def test_config_the_pull_request_s_head_does_not_hold_is_refused(
    tmp_path: Path,
) -> None:
    """Its checks are of another commit: push first."""
    meta, forge = make_meta(tmp_path), FakeForge()
    open_config_pull(meta, forge)
    org_yml = meta / "org.yml"
    org_yml.write_text(org_yml.read_text().replace("A trial", "The trial"))
    commit_all(meta, "chore: reword lean, not pushed")

    run = Run(meta, forge, tmp_path / "w", pull=False)

    assert run.code == 1
    assert run.records()[-1].state == "APPROVAL"
    assert "push" in run.records()[-1].text
    assert forge.writes() == []


def test_force_overrides_the_checks_and_names_each_it_overrode(tmp_path: Path) -> None:
    """The principal's override; it never reaches a reconciler."""
    meta, forge = make_meta(tmp_path), FakeForge()
    open_config_pull(meta, forge, checks={**BEFORE_APPROVAL, "unit": "pending"})

    run = Run(meta, forge, tmp_path / "w", pull=False, force=True)

    assert run.code == 0, run.states()
    overridden = [r for r in run.records() if "overridden by --force" in r.text]
    assert [r.text for r in overridden] == [
        "overridden by --force: check unit (pending)",
        "overridden by --force: check suite 7 of GitHub Actions (in_progress)",
    ]
    assert forge.repos["lean"].branches == ["main"]
    assert all("--force" not in cmd for cmd, _ in run.exec.calls)


def test_without_a_pull_request_apply_writes_nothing(tmp_path: Path) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.default_head = git(meta, "rev-parse", "origin/main")

    run = Run(meta, forge, tmp_path / "w", pull=False)

    assert run.code == 1
    last = run.records()[-1]
    assert last.state == "APPROVAL"
    assert "no open pull request of o/meta for branch main" in last.text
    assert forge.writes() == []


def test_a_branch_without_the_default_branch_s_newest_commit_is_refused(
    tmp_path: Path,
) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    open_config_pull(meta, forge)
    forge.default_head = "f" * 40

    with pytest.raises(ValueError, match="newest commit of main"):
        Run(meta, forge, tmp_path / "w", pull=False)
    assert forge.writes() == []


def test_a_drift_refusal_s_snapshot_goes_onto_the_open_config_pull_request(
    tmp_path: Path,
) -> None:
    """Finding 7 of the trial of #86: not a branch of its own from the default."""
    meta, forge = applied(tmp_path)
    forge.repos["lean"].variables["LABELS_SYNC_ENABLED"] = "false"

    run = Run(meta, forge, tmp_path / "w")

    last = run.records()[-1].text
    assert "onto config-lean" in last
    assert "switch" not in last
    assert f"git -C {meta} push origin config-lean" in last
    assert last.endswith("then run apply again")


PATTERN = r"claude/((?:[a-z][a-z0-9]*?)?\d+(?:-(?:[a-z][a-z0-9]*?)?\d+)*)-"


def merged(meta: Path, forge: FakeForge) -> None:
    """Merge the config pull request ``meta`` is on, and check out the default."""
    keywords = meta / ".github" / "reference-keywords.json"
    keywords.parent.mkdir()
    keywords.write_text(json.dumps({"branch_pattern": PATTERN}))
    commit_all(meta, "chore: the ticket gate's keywords")
    git(meta, "push", "-q", "origin", "HEAD:main")
    git(meta, "fetch", "-q", "origin")
    git(meta, "switch", "-q", "main")
    git(meta, "merge", "-q", "--ff-only", "origin/main")
    forge.default_head = git(meta, "rev-parse", "HEAD")
    forge.pulls.clear()


def test_after_the_merge_the_snapshot_goes_in_a_pull_request_of_its_own(
    tmp_path: Path,
) -> None:
    """Finding 7 of the trial of #86: the branch follows the config's pattern."""
    meta, forge = applied(tmp_path)
    merged(meta, forge)
    forge.repos["lean"].variables["LABELS_SYNC_ENABLED"] = "false"

    run = Run(meta, forge, tmp_path / "w", pull=False)

    assert run.code == 1
    last = run.records()[-1].text
    branch = "claude/<ticket>-snapshot-lean-20261130T1200Z"
    assert f"git -C {meta} switch -c {branch} &&" in last
    assert " -c user.name=helper-bot " in last
    assert " commit -S -F " in last
    assert "origin/main &&" not in last
    assert f"push -u origin {branch}" in last
    assert re.match(PATTERN, branch.replace("<ticket>", "7"))
    assert "<ticket>" in last.split("; then ")[-1]


def test_the_uncommitted_refusal_names_the_snapshot_when_it_is_the_only_change(
    tmp_path: Path,
) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    assert Run(meta, forge, tmp_path / "w0").code == 0

    with pytest.raises(ValueError, match="the only uncommitted change") as refused:
        Run(meta, forge, tmp_path / "w1")
    assert "snapshot/lean.yml" in str(refused.value)
    assert "the snapshot the last apply wrote" in str(refused.value)


def test_a_push_credential_without_the_workflow_scope_is_refused_before_any_write(
    tmp_path: Path,
) -> None:
    """Finding 1 of the trial of #86: the repo was created, then the push refused."""
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.scopes = ["repo"]

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 1
    # The reason first, then the plan it refuses.
    assert run.heads()[-2:] == ["refused", "plan"]
    manual = next(r for r in run.records() if r.state == "MANUAL" and "scope" in r.text)
    assert "gh auth refresh -h github.com -s workflow" in manual.text
    [refused] = run.shown[-2][1]
    assert "gh auth refresh -h github.com -s workflow" in refused.text
    assert forge.writes() == []
    assert not (meta / "snapshot").exists()


def test_an_undeclared_trait_is_manual_not_a_missing_workflow_scope(
    tmp_path: Path,
) -> None:
    """The trait's MANUAL line is the reconcile step's, not the push credential's."""
    direct = ORG_YML.replace(
        "purpose: A trial project.\n",
        "purpose: A trial project.\n    direct_pushes: true\n",
    )
    meta, forge = make_meta(tmp_path, direct), FakeForge()

    run = Run(meta, forge, tmp_path / "w")

    assert "refused" not in run.heads()
    assert not any("workflow scope" in record.text for record in run.records())
    manual = [r for r in run.records() if r.state == "MANUAL"]
    assert any("lean takes direct pushes" in record.text for record in manual)
    assert ("o/lean first commit", "DONE") in run.states()
    assert run.code == 1


def test_a_token_that_names_no_scopes_is_a_note_and_the_stamp_goes_on(
    tmp_path: Path,
) -> None:
    """A fine-grained or app token answers without X-OAuth-Scopes: it cannot be read."""
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.scopes = None

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 0, run.states()
    note = next(r for r in run.records() if r.state == "NOTE" and "scopes" in r.text)
    assert note.what == "o/lean first commit"
    assert ("o/lean first commit", "DONE") in run.states()


AUTO_MERGE = "lean allow_auto_merge: false, declared true"


def test_auto_merge_the_free_plan_never_applies_is_a_note_not_a_fix(
    tmp_path: Path,
) -> None:
    """Finding 2 of the trial of #86: reported FIXED, then DRIFT on every status."""
    meta, forge = make_meta(tmp_path), FakeForge()
    open_config_pull(meta, forge)
    exec_ = ForgeExec(forge)
    exec_.out = {"sync-gh-repo-settings.sh": f"FIXED   {AUTO_MERGE}\n"}
    shown: list[tuple[str, list[Record]]] = []

    code = apply_repo(
        resolve("lean", str(meta)),
        run=forge,
        git=local_git,
        exec_=exec_,
        stamp=stamp_answers,
        workdir=tmp_path / "w",
        confirm=lambda: True,
        now=lambda: NOW,
        show=lambda head, records: shown.append((head, records)),
    )

    assert code == 0, [(r.what, r.state, r.text) for _, rs in shown for r in rs]
    result = dict(shown)["result"]
    auto = [r for r in result if r.text.startswith("settings: ")]
    assert [r.state for r in auto] == ["NOTE"]
    assert "a limit of the plan" in auto[0].text
    check = [r for r in result if r.text.startswith("NOTE o/lean: allow_auto_merge")]
    assert [r.what for r in check] == ["o/lean check"]
    assert not any(r.state == "DONE" and "allow_auto_merge" in r.text for r in result)


def test_a_fix_live_does_not_hold_after_the_run_is_not_claimed(
    tmp_path: Path,
) -> None:
    """Finding 2 of the trial of #86: apply compares live after the reconcile."""
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.plan = None
    open_config_pull(meta, forge)
    exec_ = ForgeExec(forge)
    exec_.out = {"sync-gh-repo-settings.sh": f"FIXED   {AUTO_MERGE}\n"}
    shown: list[tuple[str, list[Record]]] = []

    code = apply_repo(
        resolve("lean", str(meta)),
        run=forge,
        git=local_git,
        exec_=exec_,
        stamp=stamp_answers,
        workdir=tmp_path / "w",
        confirm=lambda: True,
        now=lambda: NOW,
        show=lambda head, records: shown.append((head, records)),
    )

    assert code == 1
    result = dict(shown)["result"]
    auto = next(r for r in result if r.text.startswith("settings: "))
    assert auto.state == "DRIFT"
    assert auto.text.endswith("live has false after the run: the forge did not take it")
    assert (auto.desired, auto.observed) == ("true", "false")
