"""``pandoscope order place``: place a waybill order (pandoscope#27)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

# Opens the order's pull request: the waybill's `owner/repo`, the head branch,
# the base branch, the title and the body. Returns the pull request's URL.
OpenPull = Callable[[str, str, str, str, str], str]


def place_order(
    fields: Mapping[str, Any],
    waybill: Path,
    *,
    dry_run: bool,
    session_url: str | None,
    open_pull: OpenPull,
) -> int:
    """
    Place the order with ``fields`` in the waybill clone ``waybill``.

    ``fields`` holds every field of the order but its ``id``.
    The command computes the name, with the step one more than the highest
    step among the remote's order branches of the same role, pass, tier and
    subject.
    It writes the order file in a scratch folder and runs the order check on it.
    With ``dry_run``, it prints the name and the file and stops there.
    Otherwise it creates the branch ``order/<name>`` from the waybill's default
    branch, commits ``orders/<name>.yml``, pushes, and opens the pull request
    with ``open_pull``.
    ``session_url``, when set, goes into the commit and the pull request body.
    Returns 0 when the order is placed or the dry run passes,
    and 1 when the check fails or a refusal stops the command,
    with nothing written to the waybill.
    Raises RuntimeError with git's output when a git command fails.
    """
    raise NotImplementedError


def open_pull_request(repo: str, head: str, base: str, title: str, body: str) -> str:
    """
    Open a pull request in ``repo`` from ``head`` onto ``base`` with ``gh api``.

    Returns the pull request's URL.
    Raises RuntimeError with gh's output when the call fails.
    """
    raise NotImplementedError
