"""`order check` on a fix order: its work list must not be empty (pandoscope#164)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pandoscope.cli import main

from .conftest import git

SUBJECT = "pandoscope/pandoscope#162"
REVIEW = "review_spec-fidelity_opus_pando162_2"
FIX = "implement_fix_opus_pando162_3"
FIX_ORDER = (
    f"id: {FIX}\nrole: implementer\npass: fix\nmodel_tier: opus\n"
    f"subject: {SUBJECT}\ntickets: [pandoscope/pandoscope#160]\n"
)
ANSWERS = f"answers: {REVIEW}\n"
BUILD = "implement_build_opus_pando160_1"
BUILD_ORDER = (
    f"id: {BUILD}\nrole: implementer\npass: build\nmodel_tier: opus\n"
    "subject: pandoscope/pandoscope#160\ntickets: []\n"
)
REVIEW_ORDER = (
    f"id: {REVIEW}\nrole: reviewer\npass: spec-fidelity\nmodel_tier: opus\n"
    f"subject: {SUBJECT}\ntickets: []\n"
)
FINDING = {
    "file": "src/pandoscope/cli.py",
    "line": 12,
    "rule": "The order check refuses an empty work list.",
    "input": "a fix order without work",
    "finding_basis": "decided",
    "confidence": 90,
    "finding": "The check passes a fix order without work.",
}


def result(findings: list[dict[str, object]] | None) -> str:
    """The text of the review's result file, with ``findings`` when given."""
    data: dict[str, object] = {"order_id": REVIEW, "role": "reviewer"}
    if findings is not None:
        data["findings"] = findings
    return json.dumps(data)


def entry(owner: list[str], status: str, finding: int = 0) -> dict[str, object]:
    """One entry of a disposition file."""
    return {"finding": finding, "at": "src/x.py:3", "owner": owner, "status": status}


def waybill(tmp_path: Path, *, review_branch: str | None = None) -> Path:
    """
    A clone of a waybill origin that holds ``main``, cloned as CI clones it.

    The clone fetches ``main`` alone. With ``review_branch``, the origin also
    holds the branch ``order/<REVIEW>`` with ``results/<REVIEW>.json`` of that text,
    and the clone has not fetched it.
    The clone holds ``shortcodes.json``, ``orders/`` and an empty ``dispositions/``.
    Returns the clone.
    """
    work = tmp_path / "waybill-work"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.email", "test@example.test")
    git(work, "config", "user.name", "test")
    (work / "README.md").write_text("waybill\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "chore: seed")
    if review_branch is not None:
        git(work, "switch", "-q", "-c", f"order/{REVIEW}")
        (work / "results").mkdir()
        (work / "results" / f"{REVIEW}.json").write_text(review_branch)
        git(work, "add", "-A")
        git(work, "commit", "-q", "-m", f"result: {REVIEW}")
        git(work, "switch", "-q", "main")
    origin = tmp_path / "waybill-origin.git"
    git(tmp_path, "clone", "-q", "--bare", str(work), str(origin))
    clone = tmp_path / "waybill"
    git(
        tmp_path, "clone", "-q", "--single-branch", "-b", "main", str(origin), "waybill"
    )
    (clone / "shortcodes.json").write_text(
        json.dumps({"pando": "pandoscope/pandoscope"})
    )
    (clone / "orders").mkdir()
    (clone / "dispositions").mkdir()
    (clone / "dispositions" / "README.md").write_text("# Disposition files\n")
    return clone


def dispositions(clone: Path, *entries: dict[str, object]) -> Path:
    """Write ``dispositions/review-x.yml`` with ``entries``; return its path."""
    path = clone / "dispositions" / "review-x.yml"
    path.write_text(
        json.dumps({"order": "review-x", "entries": list(entries)}, indent=2)
    )
    return path


def check(clone: Path, name: str, text: str) -> int:
    """Write ``orders/<name>.yml`` and run ``order check`` on it."""
    path = clone / "orders" / f"{name}.yml"
    path.write_text(text)
    return main(["order", "check", str(path)])


def test_a_fix_order_with_no_review_and_no_open_entry_is_refused_naming_both(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clone = waybill(tmp_path)
    # Neither entry is work for the subject: one is fixed, one is another's.
    dispositions(
        clone,
        entry([SUBJECT], "fixed pandoscope/pandoscope@abc1234"),
        entry(["pandoscope/pandoscope#161"], "open", 1),
    )
    assert check(clone, FIX, FIX_ORDER) == 1
    out = capsys.readouterr().out
    assert f"{FIX}.yml: work list:" in out, out
    assert "names no review in `answers`" in out, out
    assert str(clone / "dispositions") in out, out
    assert "`status: open`" in out, out
    assert SUBJECT in out, out
    assert "name a review" in out, out
    assert "write a disposition entry first" in out, out
    assert ": ok" not in out


def test_the_same_fix_order_passes_with_an_open_entry_that_it_owns(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clone = waybill(tmp_path)
    dispositions(clone, entry(["pandoscope/pandoscope#160", SUBJECT], "open"))
    assert check(clone, FIX, FIX_ORDER) == 0, capsys.readouterr().out


@pytest.mark.parametrize("where", ["tree", "branch"])
def test_a_fix_order_naming_a_review_with_findings_passes_without_an_entry(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], where: str
) -> None:
    # In a chain the fix order's branch stacks on the review's and carries
    # its result; otherwise the result stands on the review's own branch,
    # which a clone like CI's has not fetched.
    text = result([FINDING, FINDING])
    clone = waybill(tmp_path, review_branch=text if where == "branch" else None)
    if where == "tree":
        (clone / "results").mkdir()
        (clone / "results" / f"{REVIEW}.json").write_text(text)
    assert check(clone, FIX, FIX_ORDER + ANSWERS) == 0, capsys.readouterr().out


@pytest.mark.parametrize(
    ("branch", "said"),
    [
        (result([]), "holds no finding"),
        (result(None), "holds no finding"),
        (None, "does not exist"),
    ],
    ids=["no-finding", "no-findings-field", "no-result"],
)
def test_a_fix_order_naming_a_review_without_findings_is_refused(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    branch: str | None,
    said: str,
) -> None:
    clone = waybill(tmp_path, review_branch=branch)
    assert check(clone, FIX, FIX_ORDER + ANSWERS) == 1
    out = capsys.readouterr().out
    assert said in out, out
    assert REVIEW in out, out
    assert str(clone / "dispositions") in out, out


@pytest.mark.parametrize(
    ("branch", "said"),
    [
        (result([]), "holds no finding"),
        (None, "does not exist"),
    ],
    ids=["no-finding", "no-result"],
)
def test_a_named_review_without_findings_is_refused_whatever_the_entries_hold(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    branch: str | None,
    said: str,
) -> None:
    # A named review without findings is a slip of the placer, and an open
    # entry of the subject does not make up for it (pandoscope#164, criterion 4).
    clone = waybill(tmp_path, review_branch=branch)
    dispositions(clone, entry([SUBJECT], "open"))
    assert check(clone, FIX, FIX_ORDER + ANSWERS) == 1
    out = capsys.readouterr().out
    assert f"{FIX}.yml: work list:" in out, out
    assert said in out, out
    assert REVIEW in out, out
    assert "whatever the disposition files hold" in out, out
    assert ": ok" not in out


def test_a_review_branch_without_the_result_file_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clone = waybill(tmp_path, review_branch=result([FINDING]))
    origin = tmp_path / "waybill-origin.git"
    # The branch exists, and its result file does not.
    main_sha = git(origin, "rev-parse", "main")
    git(origin, "update-ref", f"refs/heads/order/{REVIEW}", main_sha)
    assert check(clone, FIX, FIX_ORDER + ANSWERS) == 1
    out = capsys.readouterr().out
    assert "does not exist" in out, out
    assert f"order/{REVIEW}" in out, out


@pytest.mark.parametrize(
    ("name", "text"),
    [(BUILD, BUILD_ORDER), (REVIEW, REVIEW_ORDER)],
    ids=["build", "review"],
)
def test_the_field_on_a_build_or_a_review_order_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, text: str
) -> None:
    clone = waybill(tmp_path, review_branch=result([FINDING]))
    assert check(clone, name, text + ANSWERS) == 1
    out = capsys.readouterr().out
    assert f"{name}.yml: answers:" in out, out
    assert "fix" in out, out


@pytest.mark.parametrize(
    "named",
    ["implement_build_opus_pando162_1", "review_spec-fidelity_opus_pando161_2"],
    ids=["no-review", "another-subject"],
)
def test_the_field_must_name_a_review_of_the_subject(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], named: str
) -> None:
    clone = waybill(tmp_path)
    dispositions(clone, entry([SUBJECT], "open"))
    assert check(clone, FIX, FIX_ORDER + f"answers: {named}\n") == 1
    out = capsys.readouterr().out
    assert f"{FIX}.yml: answers:" in out, out
    assert "review_<pass>_<model_tier>_pando162_<step>" in out, out


@pytest.mark.parametrize(
    ("name", "text"),
    [(BUILD, BUILD_ORDER), (REVIEW, REVIEW_ORDER)],
    ids=["build", "review"],
)
def test_a_build_or_a_review_order_is_checked_as_before(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, text: str
) -> None:
    # No git, no disposition folder: neither order reads a work list.
    (tmp_path / "shortcodes.json").write_text(
        json.dumps({"pando": "pandoscope/pandoscope"})
    )
    (tmp_path / "orders").mkdir()
    assert check(tmp_path, name, text) == 0, capsys.readouterr().out


def test_a_fix_order_in_a_waybill_without_dispositions_cannot_be_checked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clone = waybill(tmp_path, review_branch=result([FINDING]))
    (clone / "dispositions" / "README.md").unlink()
    (clone / "dispositions").rmdir()
    assert check(clone, FIX, FIX_ORDER + ANSWERS) == 1
    out = capsys.readouterr().out
    assert "cannot check" in out, out
    assert str(clone / "dispositions") in out, out


def test_a_disposition_file_without_entries_cannot_be_checked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clone = waybill(tmp_path)
    (clone / "dispositions" / "broken.yml").write_text("order: broken\n")
    assert check(clone, FIX, FIX_ORDER) == 1
    out = capsys.readouterr().out
    assert "cannot check" in out, out
    assert "broken.yml" in out, out
    assert "entries" in out, out


def test_a_review_result_that_is_no_json_cannot_be_checked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clone = waybill(tmp_path, review_branch="{not json")
    assert check(clone, FIX, FIX_ORDER + ANSWERS) == 1
    out = capsys.readouterr().out
    assert "cannot check" in out, out
    assert f"{REVIEW}.json" in out, out


def test_a_waybill_that_is_no_git_clone_cannot_look_up_a_review_branch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "shortcodes.json").write_text(
        json.dumps({"pando": "pandoscope/pandoscope"})
    )
    (tmp_path / "orders").mkdir()
    (tmp_path / "dispositions").mkdir()
    assert check(tmp_path, FIX, FIX_ORDER + ANSWERS) == 1
    out = capsys.readouterr().out
    assert "cannot check" in out, out
    assert f"order/{REVIEW}" in out, out
