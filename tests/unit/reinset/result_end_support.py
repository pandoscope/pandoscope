"""A waybill and a subject's clone for the tests of an implementer's end (#168)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .conftest import SHORTCODES, commit, fire, git, pr_clone

BUILD = "implement_build_opus_aet261_1"
BUILD_ORDER = (
    f"id: {BUILD}\nrole: implementer\npass: build\nmodel_tier: opus\n"
    "subject: pandoscope/aet#261\ntickets: [pandoscope/aet#261]\n"
)
BUILD_BRANCH = "claude/aet261-implement-1"
REVIEW = "review_spec-fidelity_opus_aet262_2"
FIX = "implement_fix_opus_aet262_3"
FIX_ORDER = (
    f"id: {FIX}\nrole: implementer\npass: fix\nmodel_tier: opus\n"
    "subject: pandoscope/aet#262\ntickets: [pandoscope/aet#261]\n"
    f"answers: {REVIEW}\n"
)
ENTRIES_FIX = "implement_fix_opus_aet262_4"
ENTRIES_FIX_ORDER = (
    f"id: {ENTRIES_FIX}\nrole: implementer\npass: fix\nmodel_tier: opus\n"
    "subject: pandoscope/aet#262\ntickets: [pandoscope/aet#261]\n"
)
REVIEWER = "review_spec-fidelity_opus_aet262_2"
REVIEWER_ORDER = (
    f"id: {REVIEWER}\nrole: reviewer\npass: spec-fidelity\nmodel_tier: opus\n"
    "subject: pandoscope/aet#262\ntickets: [pandoscope/aet#261]\n"
)
SESSION = "session_01Rat4tehU6kcpNyAdNk2eXv"
CHECKOUT = {"repository": "pandoscope/aet", "commit": "0" * 40}
WORKER = {"tickets_read": ["pandoscope/aet#261"], "discoveries": []}
FINDING = {
    "file": "a.py",
    "line": 1,
    "rule": "Every acceptance criterion gets a test.",
    "input": "x",
    "finding_basis": "decided",
    "confidence": 90,
    "finding": "No test covers it.",
}
OPEN_ENTRY = (
    "order: review-x\nentries:\n"
    "  - {finding: 0, at: 'a:1', owner: [pandoscope/aet#262], status: open}\n"
)


def env_of(name: str, session: str = SESSION) -> dict[str, str]:
    """The trigger of ``name`` and the harness's id of the session."""
    remote = "cse_" + session.removeprefix("session_")
    return {**fire(name), "CLAUDE_CODE_REMOTE_SESSION_ID": remote}


def start_record(name: str, role: str = "implementer") -> dict[str, Any]:
    """The result file as the driver writes it at session start."""
    return {
        "order_id": name,
        "role": role,
        "session_id": SESSION,
        "checkouts": [CHECKOUT],
        "state": "incomplete",
    }


def waybill(
    session_root: Path,
    name: str,
    order: str,
    *,
    role: str = "implementer",
    review: dict[str, Any] | None = None,
    review_id: str = REVIEW,
    shortcodes: dict[str, str] = SHORTCODES,
    entry: bool = True,
) -> Path:
    """
    Clone a waybill whose origin holds ``main`` and the order's branch.

    ``main`` holds the shortcodes and, with ``entry``, an open disposition
    entry that pull request 262 owns.
    The order's branch adds the order file, the result of ``review_id``
    when ``review`` is given, and the start record, as the driver pushes it.
    The clone stands on the order's branch, as the trigger checks it out.
    """
    work = session_root.parent / "waybill-work"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.email", "test@example.test")
    git(work, "config", "user.name", "test")
    (work / "shortcodes.json").write_text(json.dumps(shortcodes))
    (work / "dispositions").mkdir()
    (work / "dispositions" / "README.md").write_text("# Disposition files\n")
    entries = OPEN_ENTRY if entry else "order: review-x\nentries: []\n"
    (work / "dispositions" / "review-x.yml").write_text(entries)
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "chore: seed")
    git(work, "switch", "-q", "-c", f"order/{name}")
    (work / "orders").mkdir()
    (work / "orders" / f"{name}.yml").write_text(order)
    (work / "results").mkdir()
    if review is not None:
        (work / "results" / f"{review_id}.json").write_text(json.dumps(review))
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", f"chore(orders): place {name}")
    rel = f"results/{name}.json"
    (work / rel).write_text(json.dumps(start_record(name, role), indent=2) + "\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", f"result: {name}")
    origin = session_root.parent / "waybill-origin.git"
    git(session_root.parent, "clone", "-q", "--bare", str(work), str(origin))
    git(origin, "symbolic-ref", "HEAD", "refs/heads/main")
    git(session_root, "clone", "-q", "-b", f"order/{name}", str(origin), "waybill")
    clone = session_root / "waybill"
    git(clone, "config", "user.email", "test@example.test")
    git(clone, "config", "user.name", "test")
    return clone


def origin_of(session_root: Path) -> Path:
    return session_root.parent / "waybill-origin.git"


def on_origin(session_root: Path, name: str) -> dict[str, Any]:
    """The result file on origin's order branch."""
    shown = git(origin_of(session_root), "show", f"order/{name}:results/{name}.json")
    data: dict[str, Any] = json.loads(shown)
    return data


def write_worker(session_root: Path, name: str, **fields: Any) -> None:
    """The worker writes its keys into the result file of its waybill clone."""
    path = session_root / "waybill" / "results" / f"{name}.json"
    data = json.loads(path.read_text())
    path.write_text(json.dumps({**data, **fields}, indent=2) + "\n")


def push_build(session_root: Path, *, pull: int | None = 263) -> str:
    """Push a commit on the build's branch and, unless None, open ``pull`` on it."""
    clone = session_root / "aet"
    git(clone, "config", "user.email", "test@example.test")
    git(clone, "config", "user.name", "test")
    git(clone, "switch", "-q", "-c", BUILD_BRANCH, "origin/main")
    head = commit(clone, "built")
    git(clone, "push", "-q", "origin", f"HEAD:refs/heads/{BUILD_BRANCH}")
    if pull is not None:
        origin = session_root.parent / "aet-origin.git"
        git(origin, "update-ref", f"refs/pull/{pull}/head", head)
    return head


def make_build(session_root: Path) -> Path:
    """A session that a build order fired, with the subject's clone."""
    pr_clone(session_root, "aet", 262)
    waybill(session_root, BUILD, BUILD_ORDER)
    return session_root


def make_fix(session_root: Path) -> str:
    """A session that a fix order fired; returns the head of pull request 262."""
    head = pr_clone(session_root, "aet", 262)
    review = {**start_record(REVIEW, "reviewer"), "findings": [FINDING, FINDING]}
    waybill(session_root, FIX, FIX_ORDER, review=review, entry=False)
    return head


def entries_fix(session_root: Path) -> Path:
    """A fix order without a review: its work is the open entry on ``main``."""
    pr_clone(session_root, "aet", 262)
    return waybill(session_root, ENTRIES_FIX, ENTRIES_FIX_ORDER)


def set_status_on_main(session_root: Path, status: str) -> None:
    """The worker sets the entry's status and pushes it to ``main``."""
    work = session_root.parent / "waybill-work"
    git(work, "switch", "-q", "main")
    path = work / "dispositions" / "review-x.yml"
    path.write_text(OPEN_ENTRY.replace("status: open", f"status: '{status}'"))
    git(work, "commit", "-q", "-am", "chore(dispositions): set the status")
    git(work, "push", "-q", str(origin_of(session_root)), "main")
