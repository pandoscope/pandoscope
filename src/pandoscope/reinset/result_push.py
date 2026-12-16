"""Commit a result on its order's branch and push it (pandoscope#168)."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from pandoscope.reinset.receive import ORDER_BRANCH_PREFIX
from pandoscope.reinset.worklist import RESULTS


class PushError(Exception):
    """A result that git could not commit or push."""


def push_result(waybill: Path, order_id: str, result: dict[str, Any]) -> str | None:
    """
    Commit ``result`` on origin's ``order/<order_id>`` and push it.

    The file is ``results/<order_id>.json``, written as the driver's session start
    writes it: JSON indented by two, with a closing newline.
    The commit stands on the tip of origin's order branch and changes that file alone,
    so the push wakes a session that watches the order's pull request.
    It is made in a worktree of its own,
    so the clone ``waybill`` keeps its branch, its index and its files.
    Returns the commit's sha, or None when the tip holds that file already
    and nothing was committed.
    Raises PushError with git's own message
    when the branch cannot be fetched, the commit not made or the push refused.
    """
    branch = f"{ORDER_BRANCH_PREFIX}{order_id}"
    rel = f"{RESULTS}/{order_id}.json"
    text = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    _git(
        waybill,
        "fetch",
        "-q",
        "origin",
        f"+refs/heads/{branch}:refs/remotes/origin/{branch}",
    )
    tip = _git(waybill, "rev-parse", f"refs/remotes/origin/{branch}")
    held = subprocess.run(  # noqa: S603
        ["git", "-C", str(waybill), "show", f"{tip}:{rel}"],  # noqa: S607
        check=False,
        capture_output=True,
        text=True,
    )
    if held.returncode == 0 and held.stdout == text:
        return None
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch) / "result"
        _git(waybill, "worktree", "add", "-q", "--detach", str(work), tip)
        try:
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            (work / rel).write_text(text)
            _git(work, "add", "--", rel)
            message = f"result: {order_id}, {result.get('state')}"
            _git(work, "commit", "-q", "-m", message, "--", rel)
            sha = _git(work, "rev-parse", "HEAD")
            _git(work, "push", "-q", "origin", f"{sha}:refs/heads/{branch}")
        finally:
            _git(waybill, "worktree", "remove", "--force", str(work))
    return sha


def _git(cwd: Path, *args: str) -> str:
    """Run git in ``cwd`` and return its output; raise PushError with git's message."""
    try:
        return subprocess.run(  # noqa: S603
            ["git", "-C", str(cwd), *args],  # noqa: S607
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except subprocess.CalledProcessError as error:
        msg = f"git {' '.join(args)} in {cwd}: {error.stderr.strip()}"
        raise PushError(msg) from error
