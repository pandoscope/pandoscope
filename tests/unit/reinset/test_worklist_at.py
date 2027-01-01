"""The disposition entries of a subject at a commit of the waybill (#168)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from pandoscope.reinset.worklist import (
    Entry,
    WorkListError,
    open_entries_at,
    owned_statuses_at,
)

from .conftest import git

SUBJECT = "pandoscope/aet#262"
PLACED = (
    "order: review-x\nentries:\n"
    f"  - {{finding: 0, at: 'a:1', owner: [{SUBJECT}], status: open}}\n"
    "  - {finding: 1, owner: [pandoscope/aet#9], status: open}\n"
    f"  - {{finding: 2, owner: [{SUBJECT}], status: 'no-commit: y'}}\n"
    "  - {finding: 3, status: 'fixed x@abc1234'}\n"
)


def waybill(tmp_path: Path) -> tuple[Path, str, str, str]:
    """
    A waybill with three commits: no dispositions, the entries placed, one fixed.

    Returns the clone and the three commits in order.
    """
    repo = tmp_path / "waybill"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "test@example.test")
    git(repo, "config", "user.name", "test")
    (repo / "README.md").write_text("waybill\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: seed")
    bare = git(repo, "rev-parse", "HEAD")
    (repo / "dispositions").mkdir()
    (repo / "dispositions" / "README.md").write_text("# Disposition files\n")
    (repo / "dispositions" / "review-x.yml").write_text(PLACED)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: place")
    placed = git(repo, "rev-parse", "HEAD")
    fixed = PLACED.replace("status: open}", "status: 'fixed x@abc1234'}", 1)
    (repo / "dispositions" / "review-x.yml").write_text(fixed)
    git(repo, "commit", "-q", "-am", "chore: fix")
    return repo, bare, placed, git(repo, "rev-parse", "HEAD")


def test_open_entries_at_reads_the_files_at_the_commit(tmp_path: Path) -> None:
    repo, _, placed, fixed = waybill(tmp_path)
    assert open_entries_at(repo, placed, SUBJECT) == [
        Entry("review-x.yml", "0", "a:1", None)
    ]
    assert open_entries_at(repo, fixed, SUBJECT) == []


def test_owned_statuses_at_gives_each_entry_of_the_subject_its_status(
    tmp_path: Path,
) -> None:
    repo, _, placed, fixed = waybill(tmp_path)
    assert owned_statuses_at(repo, placed, SUBJECT) == {
        ("review-x.yml", "0"): "open",
        ("review-x.yml", "2"): "no-commit: y",
    }
    assert owned_statuses_at(repo, fixed, SUBJECT)[("review-x.yml", "0")] == (
        "fixed x@abc1234"
    )


def test_a_commit_without_dispositions_holds_no_entry(tmp_path: Path) -> None:
    repo, bare, _, _ = waybill(tmp_path)
    assert open_entries_at(repo, bare, SUBJECT) == []
    assert owned_statuses_at(repo, bare, SUBJECT) == {}


def test_an_open_entry_without_an_owner_is_an_error_naming_file_and_commit(
    tmp_path: Path,
) -> None:
    repo, _, _, _ = waybill(tmp_path)
    (repo / "dispositions" / "review-y.yml").write_text(
        "entries:\n  - {finding: 0, status: open}\n"
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: broken")
    head = git(repo, "rev-parse", "HEAD")
    with pytest.raises(WorkListError, match=f"review-y.yml at {head[:7]}"):
        open_entries_at(repo, head, SUBJECT)


def test_a_commit_git_cannot_read_is_an_error(tmp_path: Path) -> None:
    repo, _, _, _ = waybill(tmp_path)
    with pytest.raises(WorkListError, match="f" * 40):
        open_entries_at(repo, "f" * 40, SUBJECT)


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("read", [open_entries_at, owned_statuses_at])
def test_a_broken_file_read_at_a_ref_is_named_with_the_refs_commit(
    tmp_path: Path, read: Callable[[Path, str, str], object]
) -> None:
    repo, _, _, _ = waybill(tmp_path)
    (repo / "dispositions" / "review-x.yml").write_text("order: review-x\n")
    git(repo, "commit", "-q", "-am", "chore: broken")
    git(repo, "update-ref", "refs/remotes/origin/order/x", "HEAD")
    head = git(repo, "rev-parse", "HEAD")
    named = f"review-x.yml at {head[:7]} holds no list of `entries`"
    with pytest.raises(WorkListError, match=named):
        read(repo, "refs/remotes/origin/order/x", SUBJECT)
