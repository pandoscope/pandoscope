"""
A listed repository whose stamp is missing is named by ``status`` and ``apply``.

An entry that declares a stamp (every kind but ``plain``) may hold commits on
``main`` and no copier answers file (#53).
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from pandoscope.org import snapshot
from pandoscope.org.plan import Repo
from pandoscope.org.records import render_text
from pandoscope.org.reposync import StepReport, repo_steps
from pandoscope.org.seed import ANSWERS_FILE

from .fakes import FakeRun
from .forgefake import FakeForge, LiveRepo
from .metafixture import commit_all, open_config_pull
from .orgfake import OrgForge
from .test_apply import Run
from .test_apply_org import apply, checkout, on_main, ready
from .test_reposync import ANSWERS, BRANCHES, FakeStamp
from .test_status import applied
from .test_status import status as status_repo
from .test_status_org import config_checkout, fresh, status

MISSING = (
    "MISSING  o/lean first commit: main has commits; not stamped"
    " (the stamp of o/lean is missing: its default branch holds no"
    " .copier-answers.agentic.yml)"
)


# The reconcile step of a repository whose main lacks the stamp its entry declares.
LEFT = (
    "SKIPPED  o/{} reconcile: skipped (main lacks the stamp the entry declares,"
    " so apply writes nothing to the repository)"
)
# What apply org says where meta's main lacks its stamp, per path of the bootstrap.
NOT_INTO_META = (
    "SKIPPED  o/meta config: org.yml, the snapshot check and the first snapshots"
    " are not committed into https://github.com/o/meta.git: its main lacks the"
    " stamp its entry declares, so apply writes nothing to it; once it holds its"
    " stamp, run apply org from {meta} again"
)
NOT_ONTO_MAIN = (
    "SKIPPED  o/meta snapshot: the first snapshots are not committed into"
    " https://github.com/o/meta.git: its main lacks the stamp its entry declares,"
    " so apply writes nothing to it; once it holds its stamp, run apply org from"
    " {meta} again"
)
# Two stores: sessions was stamped from its own subtemplate, evidence from another.
STORES = """\
  - name: sessions
    kind: store
    store: session-memory
    purpose: Sessions.
  - name: evidence
    kind: store
    store: evidence-memory
    purpose: Evidence.
"""
OTHER = (
    "MANUAL   o/evidence first commit: main has commits; not stamped again"
    " (the answers file of o/evidence names subtemplate 'decision-memory',"
    " not the entry's store 'evidence-memory')"
)
STORE = Repo("app", "Sessions.", {"agentic_subtemplate": "session-memory"})


def add_stores(meta: Path, forge: FakeForge) -> None:
    """List the two stores in ``meta``'s org file, both with commits on main."""
    path = meta / "org.yml"
    path.write_text(path.read_text() + STORES)
    commit_all(meta, "chore: add two stores")
    stamped = {"sessions": "session-memory", "evidence": "decision-memory"}
    for name, subtemplate in stamped.items():
        forge.repos[name] = LiveRepo(name, True, "A store.", ["main"])
        forge.hold_stamp(name, subtemplate)


def store_step(answers: str, tmp_path: Path) -> StepReport:
    """The first commit step of a store entry whose answers file is ``answers``."""
    encoded = base64.b64encode(answers.encode()).decode()
    run = FakeRun(
        {
            ("gh", "api", "repos/o/app"): "app\n",
            BRANCHES: "main\n",
            ANSWERS: json.dumps({"content": encoded}),
        }
    )
    reports = repo_steps(
        "o", STORE, tmp_path, run=run, stamp=FakeStamp(), template_ref="v5.0.2"
    )
    return reports[1]


def drop_stamp(forge: FakeForge, name: str) -> None:
    """Take the answers file off ``name``'s main: commits that no stamp made."""
    del forge.files[forge.answers_key(name)]


def writes_to(forge: FakeForge, name: str) -> list[tuple[str, ...]]:
    """The commands that change ``o/name``."""
    repo, path = f"o/{name}", f"repos/o/{name}"
    return [
        cmd
        for cmd in forge.writes()
        if any(arg in (repo, path) or arg.startswith(f"{path}/") for arg in cmd)
    ]


def test_status_org_names_only_a_stamped_entry_with_commits_and_no_answers_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)
    drop_stamp(forge, "lean")
    # meta declares a stamp and is empty; waybill is plain and has commits.
    forge.repos["meta"] = LiveRepo("meta", private=True, description="Org config.")
    forge.repos["waybill"] = LiveRepo("waybill", True, "Orders.", ["main"])

    code, lines = status(meta, forge, capsys)

    assert [line for line in lines if "stamp of" in line] == [MISSING]
    assert any(line.startswith("CHANGE   o/meta first commit:") for line in lines)
    assert code == 1
    assert forge.writes() == []


def test_the_note_on_the_first_commit_s_author_stands_beside_the_missing_stamp(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)
    drop_stamp(forge, "lean")
    forge.first_commits["lean"] = ("human", False)

    _, lines = status(meta, forge, capsys)

    assert MISSING in lines
    assert any(
        line.startswith("NOTE     o/lean first commit: the first commit on main")
        for line in lines
    )


def test_status_repo_names_the_member_whose_stamp_is_missing(tmp_path: Path) -> None:
    meta, forge, _ = applied(tmp_path)
    drop_stamp(forge, "lean")

    report, _ = status_repo(meta, forge, tmp_path)

    assert MISSING in [render_text(record) for record in report.records]
    assert report.code == 1


def test_apply_repo_reports_the_same_line_and_does_not_stamp(tmp_path: Path) -> None:
    meta, forge, _ = applied(tmp_path)
    drop_stamp(forge, "lean")
    forge.commits.clear()
    forge.calls.clear()

    done = Run(meta, forge, tmp_path / "w", pull=False)

    said = [render_text(record) for record in done.records()]
    assert MISSING in said
    assert forge.commits == []
    assert not any(cmd[:2] == ("git", "init") for cmd in forge.calls)
    assert done.code == 1


def test_apply_org_reports_the_same_line_and_does_not_stamp(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = checkout(tmp_path, forge)
    drop_stamp(forge, "lean")
    open_config_pull(meta, forge)

    code, lines = apply(meta, forge, capsys)

    # Once in the plan and once in the result of the writes.
    assert lines.count(MISSING) == 2
    assert not (tmp_path / "work" / "stamps" / "lean").exists()
    assert not any("o/lean.git" in " ".join(cmd) for cmd in forge.calls)
    assert code == 1


def test_a_snapshot_that_names_a_missing_stamp_grades_status_offline(
    tmp_path: Path,
) -> None:
    meta, forge, sha = applied(tmp_path)
    taken = {"by": "apply", "config": sha, "at": "2026-11-30T12:00:00Z"}
    steps = ["exists exists", "first commit stamp missing"]
    live = snapshot.take("o", "lean", forge)
    snapshot.write(meta, "lean", live, {**taken, "steps": steps})
    commit_all(meta, "chore(snapshot): o/lean")
    forge.offline = True

    report, _ = status_repo(meta, forge, tmp_path)

    first = next(r for r in report.records if r.what == "o/lean first commit")
    assert first.state == "MISSING"


def test_status_org_shows_a_store_whose_answers_file_names_another_subtemplate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)
    add_stores(meta, forge)

    code, lines = status(meta, forge, capsys)

    assert [line for line in lines if "the answers file of" in line] == [OTHER]
    assert code == 1
    assert forge.writes() == []


def test_apply_org_shows_the_other_subtemplate_and_does_not_stamp(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = checkout(tmp_path, forge)
    add_stores(meta, forge)
    open_config_pull(meta, forge)

    code, lines = apply(meta, forge, capsys)

    # Once in the plan and once in the result of the writes.
    assert lines.count(OTHER) == 2
    assert not (tmp_path / "work" / "stamps" / "evidence").exists()
    assert not any("o/evidence.git" in " ".join(cmd) for cmd in forge.calls)
    assert code == 1


@pytest.mark.parametrize(
    ("answers", "named"),
    [
        ("agentic_subtemplate: template\n", "names subtemplate 'template'"),
        ("_commit: v5.1.0\n", "names no subtemplate"),
        ("- a list\n", "names no subtemplate"),
        ("", "names no subtemplate"),
    ],
)
def test_a_store_s_answers_file_without_its_subtemplate_is_shown(
    answers: str, named: str, tmp_path: Path
) -> None:
    line = f"the answers file of o/app {named}, not the entry's store 'session-memory'"

    assert store_step(answers, tmp_path) == StepReport(
        "first commit", "wrong stamp", [line]
    )


def test_a_store_s_answers_file_that_does_not_parse_fails_the_step(
    tmp_path: Path,
) -> None:
    step = store_step("a: [\n", tmp_path)

    assert step.state == "FAILED"
    assert f"{ANSWERS_FILE} of o/app" in step.lines[0]


def test_apply_org_writes_nothing_to_a_repository_without_its_entry_s_stamp(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = checkout(tmp_path, forge)
    add_stores(meta, forge)
    drop_stamp(forge, "lean")
    open_config_pull(meta, forge)

    _, lines = apply(meta, forge, capsys)

    assert writes_to(forge, "lean") == []
    assert writes_to(forge, "evidence") == []
    # A store stamped as its entry says is reconciled.
    assert writes_to(forge, "sessions")
    for name in ("lean", "evidence"):
        # Once in the plan and once in the result of the writes.
        assert lines.count(LEFT.format(name)) == 2


def test_apply_repo_runs_no_reconciler_where_the_stamp_is_missing(
    tmp_path: Path,
) -> None:
    meta, forge, _ = applied(tmp_path)
    drop_stamp(forge, "lean")
    pending = "DRIFT lean has_wiki: true, declared false (would fix)\n"

    done = Run(
        meta, forge, tmp_path / "w", dry_out={"sync-gh-repo-settings.sh": pending}
    )

    assert done.exec.calls == []
    assert LEFT.format("lean") in [render_text(record) for record in done.records()]
    assert done.code == 1


def pushes_to_meta(forge: FakeForge) -> list[tuple[str, ...]]:
    """The pushes into ``o/meta``, which name it by its URL."""
    return [cmd for cmd in forge.writes() if "https://github.com/o/meta.git" in cmd]


def test_the_bootstrap_commits_nothing_into_a_meta_without_its_stamp(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)
    ready(meta)
    # meta holds a commit no stamp made, and neither org.yml nor answers.
    forge.repos["meta"] = LiveRepo("meta", True, "Org config.", ["main"])

    code, lines = apply(meta, forge, capsys)

    assert pushes_to_meta(forge) == []
    assert writes_to(forge, "meta") == []
    assert not (tmp_path / "work" / "stamps" / "meta").exists()
    # Once in the plan and once in the result of the writes.
    assert lines.count(NOT_INTO_META.format(meta=meta)) == 2
    # No record says that the config went there, or to clone it from there.
    assert not any(line.startswith("DONE     o/meta config") for line in lines)
    assert not any("the config lives in" in line for line in lines)
    # The rest of the org is brought to the config all the same.
    assert any("https://github.com/o/lean.git" in cmd for cmd in forge.writes())
    assert code == 1

    # The line's way out holds: with the stamp there, a second run commits both.
    forge.hold_stamp("meta")
    _, again = apply(meta, forge, capsys)

    assert len(pushes_to_meta(forge)) == 2
    assert any(line.startswith("DONE     o/meta config:") for line in again)


def test_finishing_the_bootstrap_pushes_nothing_into_a_meta_without_its_stamp(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = on_main(tmp_path, forge)
    drop_stamp(forge, "meta")

    code, lines = apply(meta, forge, capsys)

    assert pushes_to_meta(forge) == []
    assert forge.commits == []
    # Once in the plan, which promises no commit, and once in the result.
    assert lines.count(NOT_ONTO_MAIN.format(meta=meta)) == 2
    assert not any("would commit the first snapshots" in line for line in lines)
    assert code == 1

    # The line's way out holds: the clone is clean, so a second run is not refused.
    forge.hold_stamp("meta")
    _, again = apply(meta, forge, capsys)

    assert len(pushes_to_meta(forge)) == 1
    assert any(line.startswith("DONE     o/meta snapshot:") for line in again)
