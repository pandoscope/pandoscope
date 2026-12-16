"""The work list that a fix round's task renders (pandoscope#164)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pandoscope.reinset.implement import ImplementError, implementer_task

from .conftest import git, pr_clone
from .test_implement import FIX, FIX_ORDER, PR_BRANCH, order_of

REVIEW = "review_spec-fidelity_opus_aet262_2"
SUBJECT = "pandoscope/aet#262"


def finding(file: str, line: int, text: str) -> dict[str, object]:
    """One finding of a review's result."""
    return {
        "file": file,
        "line": line,
        "rule": "Every rule is quoted verbatim.",
        "input": "an input",
        "finding_basis": "judged",
        "confidence": 60,
        "finding": text,
    }


def fix_round(session_root: Path) -> Path:
    """A pull request 262 with its branch, and the waybill's disposition folder."""
    head = pr_clone(session_root, "aet", 262)
    git(
        session_root.parent / "aet-origin.git",
        "update-ref",
        f"refs/heads/{PR_BRANCH}",
        head,
    )
    folder = session_root / "waybill" / "dispositions"
    folder.mkdir(parents=True)
    (folder / "README.md").write_text("# Disposition files\n")
    return folder


def review_result(session_root: Path, findings: list[dict[str, object]]) -> None:
    """Write the review's result into the waybill's tree, as a chain carries it."""
    results = session_root / "waybill" / "results"
    results.mkdir(parents=True, exist_ok=True)
    data = {"order_id": REVIEW, "role": "reviewer", "findings": findings}
    (results / f"{REVIEW}.json").write_text(json.dumps(data))


def disposition_file(folder: Path, name: str, entries: list[dict[str, object]]) -> None:
    """Write the disposition file ``<name>.yml`` with ``entries``."""
    (folder / f"{name}.yml").write_text(json.dumps({"order": name, "entries": entries}))


def test_the_task_lists_every_finding_of_the_named_review(session_root: Path) -> None:
    fix_round(session_root)
    review_result(
        session_root,
        [
            finding("src/a.py", 3, "The first departure."),
            finding("docs/b.md", 40, "The second departure."),
        ],
    )
    order = order_of(session_root, FIX, FIX_ORDER + f"answers: {REVIEW}\n")
    task = implementer_task(session_root, order)
    assert REVIEW in task, task
    assert "finding 0: `src/a.py:3`: The first departure." in task, task
    assert "finding 1: `docs/b.md:40`: The second departure." in task, task


def test_without_the_field_the_task_lists_the_open_entries_of_the_subject(
    session_root: Path,
) -> None:
    folder = fix_round(session_root)
    disposition_file(
        folder,
        "review-a",
        [
            {
                "finding": 0,
                "at": "src/a.py:3",
                "owner": [SUBJECT],
                "status": "open",
                "note": "The   note\nof the entry.",
            },
            {
                "finding": 1,
                "at": "src/a.py:9",
                "owner": [SUBJECT],
                "status": "fixed pandoscope/aet@abc1234",
            },
            {
                "finding": 2,
                "at": "src/c.py:1",
                "owner": ["pandoscope/aet#261"],
                "status": "open",
            },
        ],
    )
    disposition_file(
        folder,
        "review-b",
        [{"finding": "E2", "owner": ["pandoscope/aet#261", SUBJECT], "status": "open"}],
    )
    task = implementer_task(session_root, order_of(session_root, FIX, FIX_ORDER))
    assert "`review-a.yml`, finding 0 at `src/a.py:3`: The note of the entry." in task
    assert "`review-b.yml`, finding E2" in task, task
    assert "src/a.py:9" not in task, task
    assert "src/c.py:1" not in task, task
    assert "`status: open`" in task, task


def test_a_named_review_and_open_entries_both_stand_in_the_task(
    session_root: Path,
) -> None:
    folder = fix_round(session_root)
    review_result(session_root, [finding("src/a.py", 3, "The departure.")])
    disposition_file(
        folder,
        "review-a",
        [{"finding": 4, "at": "src/d.py:7", "owner": [SUBJECT], "status": "open"}],
    )
    order = order_of(session_root, FIX, FIX_ORDER + f"answers: {REVIEW}\n")
    task = implementer_task(session_root, order)
    assert "finding 0: `src/a.py:3`: The departure." in task, task
    assert "`review-a.yml`, finding 4 at `src/d.py:7`" in task, task


@pytest.mark.parametrize("answers", ["", f"answers: {REVIEW}\n"])
def test_a_fix_round_with_an_empty_work_list_is_an_error(
    session_root: Path, answers: str
) -> None:
    fix_round(session_root)
    if answers:
        review_result(session_root, [])
    order = order_of(session_root, FIX, FIX_ORDER + answers)
    with pytest.raises(ImplementError, match="write a disposition entry first"):
        implementer_task(session_root, order)


def test_a_named_review_without_findings_is_an_error_beside_open_entries(
    session_root: Path,
) -> None:
    folder = fix_round(session_root)
    review_result(session_root, [])
    disposition_file(
        folder,
        "review-a",
        [{"finding": 4, "at": "src/d.py:7", "owner": [SUBJECT], "status": "open"}],
    )
    order = order_of(session_root, FIX, FIX_ORDER + f"answers: {REVIEW}\n")
    with pytest.raises(ImplementError, match="whatever the disposition files hold"):
        implementer_task(session_root, order)


@pytest.mark.xfail(strict=True)
def test_a_task_with_findings_says_how_to_write_each_disposition(
    session_root: Path,
) -> None:
    # pandoscope#168: the result names, per finding, its commit or its reason.
    fix_round(session_root)
    review_result(session_root, [finding("src/a.py", 3, "The departure.")])
    order = order_of(session_root, FIX, FIX_ORDER + f"answers: {REVIEW}\n")
    task = implementer_task(session_root, order)
    assert "`dispositions`" in task, task
    assert '"disposition": "addressed", "commit":' in task, task
    assert '"disposition": "declined", "reason":' in task, task


def test_a_task_without_findings_asks_for_no_disposition(session_root: Path) -> None:
    folder = fix_round(session_root)
    entry = {"finding": 0, "at": "a:1", "owner": [SUBJECT], "status": "open"}
    disposition_file(folder, "review-x", [entry])
    task = implementer_task(session_root, order_of(session_root, FIX, FIX_ORDER))
    assert "`dispositions`" not in task, task
