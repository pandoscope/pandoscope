"""
A listed repository whose stamp is missing is named by ``status`` and ``apply``.

An entry that declares a stamp (every kind but ``plain``) may hold commits on
``main`` and no copier answers file (#53).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.org import snapshot
from pandoscope.org.records import render_text

from .forgefake import FakeForge, LiveRepo
from .metafixture import commit_all, open_config_pull
from .orgfake import OrgForge
from .test_apply import Run
from .test_apply_org import apply, checkout
from .test_status import applied
from .test_status import status as status_repo
from .test_status_org import config_checkout, status

MISSING = (
    "MISSING  o/lean first commit: main has commits; not stamped"
    " (the stamp of o/lean is missing: its default branch holds no"
    " .copier-answers.agentic.yml)"
)


def drop_stamp(forge: FakeForge, name: str) -> None:
    """Take the answers file off ``name``'s main: commits that no stamp made."""
    del forge.files[forge.answers_key(name)]


@pytest.mark.xfail(strict=True)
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


@pytest.mark.xfail(strict=True)
def test_status_repo_names_the_member_whose_stamp_is_missing(tmp_path: Path) -> None:
    meta, forge, _ = applied(tmp_path)
    drop_stamp(forge, "lean")

    report, _ = status_repo(meta, forge, tmp_path)

    assert MISSING in [render_text(record) for record in report.records]
    assert report.code == 1


@pytest.mark.xfail(strict=True)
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


@pytest.mark.xfail(strict=True)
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


@pytest.mark.xfail(strict=True)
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
