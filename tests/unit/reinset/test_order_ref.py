"""The composer reads the order from origin's order branch (pandoscope#128)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pandoscope.reinset.compose import compose
from pandoscope.reinset.receive import OrderError, find_order

from .conftest import ENV_RUN7_FIRED, SHORTCODES, fire, git, pr_clone

# A review of a pull request of the waybill itself:
# the clone that holds the order is the clone the composer switches.
NAME = "review_spec-fidelity_sonnet_wb185_1"
BRANCH = f"order/{NAME}"
PLACED = f"orders/{NAME}.yml"
ORDER = (
    f"id: {NAME}\nrole: reviewer\npass: spec-fidelity\nmodel_tier: sonnet\n"
    "subject: pandoscope/waybill#185\nbase: feature\ntickets: []\n"
)
MAP = json.dumps({**SHORTCODES, "wb": "pandoscope/waybill"})
FILES = {"shortcodes.json": MAP, PLACED: ORDER}


def fired_waybill(session_root: Path, files: dict[str, str] = FILES) -> str:
    """
    Make the waybill clone of a session that the order's pull request fired.

    The origin holds pull request 185 and the order's branch with ``files``.
    The clone has the order's branch checked out.

    Returns:
        The head of pull request 185.

    """
    head = pr_clone(session_root, "waybill", 185)
    work = session_root.parent / "waybill-origin-work"
    git(work, "switch", "-q", "-c", BRANCH, "main")
    for name, text in files.items():
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", f"chore(orders): place {NAME}")
    git(work, "push", "-q", str(session_root.parent / "waybill-origin.git"), BRANCH)
    clone = session_root / "waybill"
    git(clone, "fetch", "-q", "origin")
    git(clone, "switch", "-q", "--detach", f"origin/{BRANCH}")
    return head


def switch_to_the_reviewed_head(session_root: Path, head: str) -> None:
    """Switch the waybill clone as the composer does before a review."""
    branch = "claude/review-spec-fidelity-sonnet-wb185"
    git(session_root / "waybill", "switch", "-q", "-C", branch, head)


@pytest.mark.xfail(strict=True)
def test_the_order_is_read_with_the_clone_on_the_reviewed_head(
    session_root: Path,
) -> None:
    head = fired_waybill(session_root)
    switch_to_the_reviewed_head(session_root, head)
    order = find_order(fire(NAME), session_root)
    assert order is not None
    assert (order.role, order.subject) == ("reviewer", "pandoscope/waybill#185")
    assert order.path == session_root / "waybill" / PLACED


@pytest.mark.xfail(strict=True)
def test_a_resume_of_a_review_of_a_waybill_pull_request_composes_the_reviewer(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    head = fired_waybill(session_root)
    review = session_root / "skills" / "original" / "thread-ledger" / "review"
    review.mkdir(parents=True)
    (review / "spec-fidelity.md").write_text("Review pull request {{ n }}.\n")
    (review.parent / "SKILL.md").write_text("---\nname: thread-ledger\n---\n")
    env = {**ENV_RUN7_FIRED, **fire(NAME)}
    first = compose(env, session_root, home, path_dirs)
    assert first.role == "reviewer", first.errors
    assert git(session_root / "waybill", "rev-parse", "HEAD") == head
    resumed = compose(env, session_root, home, path_dirs)
    assert resumed.errors == []
    assert resumed.role == "reviewer"
    assert "Review pull request 185." in resumed.render_text


@pytest.mark.xfail(strict=True)
def test_an_order_that_only_the_tree_holds_raises_naming_the_file(
    session_root: Path,
) -> None:
    fired_waybill(session_root, {"shortcodes.json": MAP})
    path = session_root / "waybill" / PLACED
    path.parent.mkdir()
    path.write_text(ORDER)
    with pytest.raises(OrderError, match=rf"{NAME}\.yml"):
        find_order(fire(NAME), session_root)


@pytest.mark.xfail(strict=True)
def test_the_shortcodes_come_from_the_order_branch_whatever_the_tree_holds(
    session_root: Path,
) -> None:
    fired_waybill(session_root)
    (session_root / "waybill" / "shortcodes.json").write_text("no JSON")
    (session_root / "waybill" / "repo-codes.json").write_text("{}")
    order = find_order(fire(NAME), session_root)
    assert order is not None
    assert order.code == "wb"


@pytest.mark.xfail(strict=True)
def test_an_order_branch_without_the_shortcodes_raises_naming_the_file(
    session_root: Path,
) -> None:
    fired_waybill(session_root, {PLACED: ORDER})
    (session_root / "waybill" / "shortcodes.json").write_text(MAP)
    with pytest.raises(OrderError, match=r"shortcodes\.json"):
        find_order(fire(NAME), session_root)


@pytest.mark.xfail(strict=True)
def test_a_second_shortcodes_map_on_the_order_branch_raises(
    session_root: Path,
) -> None:
    fired_waybill(session_root, {**FILES, "orders/repo-codes.json": "{}"})
    (session_root / "waybill" / "orders" / "repo-codes.json").unlink()
    with pytest.raises(OrderError, match=r"orders/repo-codes\.json"):
        find_order(fire(NAME), session_root)


def test_a_tracked_order_branch_is_read_without_asking_origin(
    session_root: Path,
) -> None:
    fired_waybill(session_root)
    origin = session_root.parent / "waybill-origin.git"
    origin.rename(session_root.parent / "waybill-gone.git")
    order = find_order(fire(NAME), session_root)
    assert order is not None
    assert order.role == "reviewer"


def forget_the_order_branch(session_root: Path) -> None:
    """Drop the tracking ref: the harness checks out a head and tracks no ref of it."""
    git(session_root / "waybill", "update-ref", "-d", f"refs/remotes/origin/{BRANCH}")


@pytest.mark.xfail(strict=True)
def test_the_order_branch_is_fetched_when_the_clone_tracks_none(
    session_root: Path,
) -> None:
    head = fired_waybill(session_root)
    switch_to_the_reviewed_head(session_root, head)
    forget_the_order_branch(session_root)
    order = find_order(fire(NAME), session_root)
    assert order is not None
    assert order.role == "reviewer"


@pytest.mark.xfail(strict=True)
def test_a_fetch_that_fails_raises_naming_the_file(session_root: Path) -> None:
    fired_waybill(session_root)
    forget_the_order_branch(session_root)
    origin = session_root.parent / "waybill-origin.git"
    git(origin, "update-ref", "-d", f"refs/heads/{BRANCH}")
    with pytest.raises(OrderError, match=rf"{NAME}\.yml.*git fetch"):
        find_order(fire(NAME), session_root)
