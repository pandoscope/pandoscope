"""Fixtures: measured CCoW environment dumps and a sandboxed session root."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

# Measured 2026-09-03 (skills#179 §3.1).
# Values that are ids, emails or URLs are stand-ins: the dumps record
# them as <set>. Run 7 is a Routine-fired session, run 5 a UI-created one.
MEASURED_COMMON = {
    "CLAUDECODE": "1",
    "CLAUDE_CODE_CHILD_SESSION": "1",
    "CLAUDE_CODE_REMOTE": "true",
    "CLAUDE_CODE_REMOTE_ENVIRONMENT_TYPE": "cloud_default",
    "CLAUDE_CODE_VERSION": "2.1.42",
    "CLAUDE_CODE_SESSION_ID": "sess-fixture-0001",
    "CLAUDE_CODE_REMOTE_SESSION_ID": "sess-fixture-0001",
    "CLAUDE_CODE_USER_EMAIL": "Principal@Example.test",
    "CLAUDE_EFFORT": "high",
    "SESSION_MEMORY_URL": "https://forge.example.test/org/session-memory.git",
}
ENV_RUN7_FIRED = {**MEASURED_COMMON, "CLAUDE_CODE_ENTRYPOINT": "remote_trigger"}
ENV_RUN5_UI = {**MEASURED_COMMON, "CLAUDE_CODE_ENTRYPOINT": "remote"}
ORG_SALT = "fixture-org-salt"


def git(cwd: Path, *args: str) -> str:
    """Run git in ``cwd`` and return stdout, raising on failure."""
    result = subprocess.run(  # noqa: S603
        ["git", "-C", str(cwd), *args],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


@pytest.fixture
def session_root(tmp_path: Path) -> Path:
    """A session root with a session-memory clone and two stamped clones."""
    root = tmp_path / "session"
    root.mkdir()
    store = root / "session-memory"
    store.mkdir()
    git(store, "init", "-q", "-b", "main")
    git(store, "config", "user.email", "test@example.test")
    git(store, "config", "user.name", "test")
    (store / "README.md").write_text("session-memory\n")
    git(store, "add", "-A")
    git(store, "commit", "-q", "-m", "chore: seed")
    for slug, kind in (("skills", "skills"), ("meta", "ops")):
        clone = root / slug
        clone.mkdir()
        (clone / ".copier-answers.agentic.yml").write_text(
            f"agentic_project_slug: {slug}\n"
            f"agentic_project_kind: {kind}\n"
            "agentic_forge: github\n"
        )
    return root


@pytest.fixture
def home(tmp_path: Path) -> Path:
    """A sandboxed HOME."""
    path = tmp_path / "home"
    (path / ".claude").mkdir(parents=True)
    return path


@pytest.fixture
def path_dirs(tmp_path: Path) -> list[Path]:
    """A PATH holding two of the probed tools and one stranger."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("uv", "node", "stranger"):
        tool = bin_dir / name
        tool.write_text("#!/bin/sh\n")
        tool.chmod(0o755)
    return [bin_dir]


def commit(cwd: Path, name: str) -> str:
    """Commit one new file in ``cwd`` and return the commit sha."""
    (cwd / name).write_text(f"{name}\n")
    git(cwd, "add", "-A")
    git(cwd, "commit", "-q", "-m", f"chore: {name}")
    return git(cwd, "rev-parse", "HEAD")


def pr_clone(
    session_root: Path, name: str, number: int, *, on_main: bool = False
) -> str:
    """
    Clone a repository whose pull request ``number`` stacks on ``feature``.

    The origin holds ``main``, ``feature`` one commit above it,
    a stale ``old`` below ``main``,
    and ``refs/pull/<n>/head`` one commit above ``feature``.
    The clone lands at ``<session_root>/<name>``.
    Returns the head sha.
    With ``on_main`` the pull request forks from ``main`` instead,
    ``main`` then moves on, and ``feature`` merges into it.
    """
    work = session_root.parent / f"{name}-origin-work"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.email", "test@example.test")
    git(work, "config", "user.name", "test")
    commit(work, "seed")
    git(work, "branch", "old")
    commit(work, "main-2")
    git(work, "switch", "-q", "-c", "feature")
    commit(work, "feature-1")
    if on_main:
        git(work, "switch", "-q", "-c", "pr", "main")
    head = commit(work, "pr-1")
    git(work, "update-ref", f"refs/pull/{number}/head", head)
    git(work, "reset", "-q", "--hard", "HEAD~1")
    git(work, "switch", "-q", "main")
    if on_main:
        git(work, "branch", "-q", "-D", "pr")
        commit(work, "main-3")
        git(work, "merge", "-q", "--no-edit", "feature")
    origin = session_root.parent / f"{name}-origin.git"
    git(session_root.parent, "clone", "-q", "--mirror", str(work), str(origin))
    git(session_root, "clone", "-q", str(origin), name)
    # The clone names its forge repository, as a session clone does;
    # git fetches from the local mirror in its place.
    forge = f"https://github.com/pandoscope/{name}"
    git(session_root / name, "remote", "set-url", "origin", forge)
    git(session_root / name, "config", f"url.{origin}.insteadOf", forge)
    # A session clone carries no origin/HEAD (measured 2026-09-24).
    git(session_root / name, "remote", "set-head", "origin", "-d")
    return head


# The waybill's shortcodes file: shortcode to repository (pandoscope#61).
SHORTCODES = {"aet": "pandoscope/aet", "pando": "pandoscope/pandoscope"}


def write_waybill_order(session_root: Path, name: str, text: str) -> Path:
    """
    Write ``waybill/orders/<name>.yml`` and the waybill's shortcodes file.

    Both also stand on origin's order branch of the waybill clone
    (``place_on_order_branch``).

    Returns the order's path.
    """
    waybill = session_root / "waybill"
    orders = waybill / "orders"
    orders.mkdir(parents=True, exist_ok=True)
    (waybill / "shortcodes.json").write_text(json.dumps(SHORTCODES))
    path = orders / f"{name}.yml"
    path.write_text(text)
    place_on_order_branch(session_root, name)
    return path


def place_on_order_branch(session_root: Path, name: str) -> None:
    """
    Commit the waybill's tree as origin's ``order/<name>``, as the clone tracks it.

    Makes ``<session_root>/waybill`` a clone if it is none, commits its tree
    and points ``refs/remotes/origin/order/<name>`` at the commit.
    """
    waybill = session_root / "waybill"
    if not (waybill / ".git").exists():
        git(waybill, "init", "-q")
    git(waybill, "add", "-A")
    git(waybill, "commit", "-q", "--allow-empty", "-m", f"chore(orders): place {name}")
    git(waybill, "update-ref", f"refs/remotes/origin/order/{name}", "HEAD")


def fire(name: str) -> dict[str, str]:
    """The trigger of a Routine that fires from the order branch of ``name``."""
    return {
        "CCR_TRIGGER_SOURCE": "github",
        "CCR_TRIGGER_EVENT": "pull_request.opened",
        "CCR_TRIGGER_REPO": "pandoscope/waybill",
        "CCR_TRIGGER_PR_NUMBER": "5",
        "CCR_TRIGGER_HEAD_REF": f"order/{name}",
        "CCR_TRIGGER_BASE_REF": "main",
        "CCR_TRIGGER_HEAD_SHA": "3cb001e",
    }


# pandoscope#146, pandoscope/skills#342, ruling S1Q13 of 2026-12-10:
# a session whose Stop hook runs the thread ledger's checks
# ends each turn with the turn's reference list.
# The command is the one pandoscope/skills#346 built.
REFERENCES_COMMAND = 'node "$LEDGER" references --repos "$HEARTBEAT_REPO_ROOT"'
TURN_END = (
    f"Before a turn ends, run `{REFERENCES_COMMAND}`, "
    "`LEDGER` being the thread-ledger skill's `ledger.mjs` "
    "and `HEARTBEAT_REPO_ROOT` the directory that holds the session's clones. "
    "End the reply with the attention lines, "
    "what the principal must read or answer and nothing that is only information, "
    "and under them the command's output, verbatim."
)
# pandoscope#158: the review driver claims a session whose waybill order names
# this role, and the heartbeat then exits before its checks run.
# Read in pandoscope/meta, environment/hooks/sk56-sentinel.sh
# (`review-driver.mjs --is-review` first, exit 0 on a match),
# and in pandoscope/skills, original/thread-ledger/review/policy.mjs
# (`orderRun` matches an order whose `role` is `reviewer`).
REVIEW_DRIVER_ROLE = "reviewer"


def write_ledger_paragraph(skill: Path, text: str = TURN_END) -> Path:
    """
    Give the thread-ledger skill at ``skill`` its paragraph file (pandoscope#167).

    The file stands for `original/thread-ledger/role-paragraph.md`
    of pandoscope/skills: the paragraph, its lines broken at clauses,
    for every role but the one whose sessions the review driver claims.

    Args:
        skill: the skill's folder; it must exist.
        text: the paragraph.

    Returns:
        The path of the written file.

    """
    lines = text.replace(", ", ",\n").replace(". ", ".\n")
    path = skill / "role-paragraph.md"
    path.write_text(
        "---\n"
        "title: The turn's end\n"
        "# The roles whose sessions run no Stop check of this skill.\n"
        f"except_roles: [{REVIEW_DRIVER_ROLE}]\n"
        "---\n"
        "\n"
        f"{lines}\n"
    )
    return path
