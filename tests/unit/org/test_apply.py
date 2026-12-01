"""
``apply repo`` end to end against the fakes (#77).

The repository is a new private member repository of an org on GitHub Free.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from pandoscope.org.apply import Confirm, apply_repo
from pandoscope.org.configpull import SNAPSHOT_GATE
from pandoscope.org.forge import run as local_git
from pandoscope.org.member import resolve, uncommitted
from pandoscope.org.records import Record
from pandoscope.org.seed import ANSWERS_FILE

from .forgefake import FakeForge, ForgeExec, LiveRepo
from .metafixture import AGENT_IDENTITY, commit_all, git, make_meta, open_config_pull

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
        *,
        pull: bool = True,
        force: bool = False,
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
            stamp=stamp_answers,
            template_ref="v5.1.0",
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
    message = Path(ready.text.split(" commit -F ")[1].split(" && ")[0])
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
    assert last.endswith(f"then merge pull request {PULL}")


@pytest.mark.parametrize("state", ["pending", "failure"])
def test_apply_refuses_to_write_until_every_check_on_the_head_is_green(
    tmp_path: Path, state: str
) -> None:
    """The principal's fourth ruling on #75: a pending check refuses as a failed one."""
    meta, forge = make_meta(tmp_path), FakeForge()
    open_config_pull(meta, forge, checks={"merge approval": state, "lint": "success"})

    run = Run(meta, forge, tmp_path / "w", pull=False)

    assert run.code == 1
    last = run.records()[-1]
    assert last.state == "APPROVAL"
    assert f"pull request {PULL}" in last.text
    assert f"merge approval ({state})" in last.text
    assert "lint" not in last.text
    assert "--force" in last.text
    assert forge.writes() == []
    assert not (meta / "snapshot").exists()


def test_the_snapshot_gate_is_left_out_since_it_turns_green_only_after_apply(
    tmp_path: Path,
) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    checks = {"merge approval": "success", SNAPSHOT_GATE: "failure"}
    open_config_pull(meta, forge, checks=checks)

    run = Run(meta, forge, tmp_path / "w", pull=False)

    assert run.code == 0, run.states()


def test_a_head_without_any_check_is_refused(tmp_path: Path) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    open_config_pull(meta, forge, checks={})

    run = Run(meta, forge, tmp_path / "w", pull=False)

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
    open_config_pull(meta, forge, checks={"merge approval": "pending"})

    run = Run(meta, forge, tmp_path / "w", pull=False, force=True)

    assert run.code == 0, run.states()
    overridden = [r for r in run.records() if "overridden by --force" in r.text]
    assert [r.text for r in overridden] == [
        "overridden by --force: check merge approval (pending)"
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
    assert run.heads()[-1] == "refused"
    manual = next(r for r in run.records() if r.state == "MANUAL" and "scope" in r.text)
    assert "gh auth refresh -h github.com -s workflow" in manual.text
    assert "gh auth refresh -h github.com -s workflow" in run.records()[-1].text
    assert forge.writes() == []
    assert not (meta / "snapshot").exists()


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
        template_ref="v5.1.0",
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
        template_ref="v5.1.0",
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


def test_the_stamp_commit_is_authored_and_signed_by_the_org_s_agent(
    tmp_path: Path,
) -> None:
    """Finding 3 of the trial of #86: it took the runner's global git identity."""
    meta, forge = make_meta(tmp_path), FakeForge()

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 0, run.states()
    (commit,) = forge.commits
    assert f"--author={AGENT_IDENTITY}" in commit
    assert "-S" in commit
    assert "user.name=helper-bot" in commit
    assert f"user.email={AGENT_IDENTITY.split('<')[1].rstrip('>')}" in commit
    assert f"include.path={meta / '.secrets' / 'agent.gitconfig'}" in commit
    message = commit[commit.index("-m") + 1]
    assert "Reproducible: a second stamp of these inputs is expected to match" in (
        message
    )


@pytest.mark.parametrize("terminal", [True, False])
@pytest.mark.parametrize(
    ("setup", "said"),
    [
        (
            lambda meta, forge: (meta / ".secrets" / "agent.gitconfig").unlink(),
            "agent.gitconfig is missing",
        ),
        (
            lambda meta, forge: forge.signing_keys.update({"helper-bot": []}),
            "is not one of helper-bot's SSH signing keys on the forge",
        ),
    ],
)
def test_a_stamp_the_agent_cannot_sign_is_refused_after_the_plan_before_any_write(
    tmp_path: Path,
    setup: Callable[[Path, FakeForge], object],
    said: str,
    *,
    terminal: bool,
) -> None:
    """
    The ruling on finding 3 of the trial of #86: never another identity.

    Finding 4 of the fourth sonnet review of #86: refused as a missing workflow
    scope is, after the plan with exit 1, not with exit 2 and no plan.
    """
    meta, forge = make_meta(tmp_path), FakeForge()
    setup(meta, forge)
    asked: list[bool] = []

    def confirm() -> bool:
        asked.append(True)
        return True

    run = Run(meta, forge, tmp_path / "w", confirm=confirm if terminal else None)

    assert run.code == 1
    assert run.heads()[-1] == "refused"
    assert ("o/lean first commit", "CHANGE") in run.states()
    refused = run.records()[-1]
    assert refused.state == "INFO"
    assert refused.text.startswith("refused before any write: ")
    assert said in refused.text
    assert asked == []
    assert forge.writes() == []
    assert forge.commits == []
    assert not (meta / "snapshot").exists()
