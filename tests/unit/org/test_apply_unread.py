"""
``apply repo`` on a section of live it may not read, against the fakes (#77).

Ruling 1 of #75: an unread section is UNREAD, graded unknown, names nobody,
and the run exits 3. A write must not rest on state it could not read
(finding 1 of the mythos review of #86).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.org.forge import run as local_git
from pandoscope.org.member import uncommitted
from pandoscope.org.records import UNKNOWN

from .forgefake import NOT_ADMIN, FakeForge
from .metafixture import commit_all, make_meta
from .test_apply import Run, applied

# A settings change the dry run reports, so the plan has a change to approve.
CHANGE = {"sync-gh-repo-settings.sh": "DRIFT   lean has_wiki: true, declared false\n"}


@pytest.mark.parametrize("recorded", [False, True], ids=["live only", "both"])
def test_an_unread_section_apply_does_not_write_is_unread_and_exits_3(
    tmp_path: Path, recorded: bool
) -> None:
    """
    Webhooks answer HTTP 404 to this login; the plan has no change.

    The run that creates the repository reads the webhooks only after
    the create, and it exits 3 when they are unread there (finding 0
    of the second mythos review of #86).
    """
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.refusal = NOT_ADMIN
    if recorded:
        forge.refused = {"hooks"}
    created = Run(meta, forge, tmp_path / "w0")
    assert created.code == (3 if recorded else 0), created.states()
    commit_all(meta, "chore(snapshot): o/lean after apply")
    forge.refused = {"hooks"}
    writes = len(forge.writes())

    run = Run(meta, forge, tmp_path / "w", confirm=None)

    unread = [r for r in run.records() if r.what == "o/lean webhooks"]
    assert [(r.state, r.grade, r.who) for r in unread] == [
        ("UNREAD", UNKNOWN, "nobody")
    ]
    assert run.code == 3, run.states()
    assert len(forge.writes()) == writes
    assert uncommitted(meta, local_git) == []


def test_an_unread_section_the_run_writes_refuses_before_any_write(
    tmp_path: Path,
) -> None:
    """The variables are unread, and the confs declare variables: exit 3."""
    meta, forge = applied(tmp_path)
    forge.refused = {"actions/variables"}
    writes = len(forge.writes())

    run = Run(meta, forge, tmp_path / "w", dry_out=CHANGE)

    assert ("o/lean variables", "UNREAD") in run.states()
    assert run.heads()[-1] == "refused"
    assert "refused before any write" in run.shown[-1][1][0].text
    assert run.code == 3, run.states()
    assert len(forge.writes()) == writes
    assert all("--dry-run" in cmd for cmd, _ in run.exec.calls)


def test_an_unread_section_apply_does_not_write_lets_it_go_on_with_exit_3(
    tmp_path: Path,
) -> None:
    """An approved plan with a change runs, and the result keeps the UNREAD."""
    meta, forge = applied(tmp_path)
    forge.refused = {"hooks"}

    run = Run(meta, forge, tmp_path / "w", dry_out=CHANGE)

    assert run.heads()[-1] == "result"
    result = dict(run.shown)["result"]
    assert ("o/lean webhooks", "UNREAD") in [(r.what, r.state) for r in result]
    assert run.code == 3, run.states()
