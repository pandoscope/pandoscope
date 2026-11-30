"""
The verb-first repo commands: ``init repo``, ``status repo``, ``apply repo`` (#77).

Parsed arguments in, printed records out, the exit code back
(``records`` names the codes).
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import datetime

from pandoscope.org import forge, reconcile
from pandoscope.org.apply import Confirm
from pandoscope.org.seed import Stamp
from pandoscope.org.wizard import Ask
from pandoscope.stamp import stamp

# The flags of the org commands' generated confs, which a member's reconcile refuses.
GENERATED_FLAGS = ("secrets", "release_bot_app", "release_bot_client_id", "board_url")


def utc_now() -> datetime:
    """Return the time now, in UTC."""
    raise NotImplementedError


def terminal_confirm() -> Confirm | None:
    """
    Return how the owner approves a plan at this terminal; None without one.

    A terminal is a standard input and output that are both a TTY.
    """
    raise NotImplementedError


def run_status_repo(
    args: argparse.Namespace,
    *,
    run: forge.Run = forge.run,
    git: forge.Run = forge.run,
    exec_: reconcile.Exec = reconcile.run_script,
    now: Callable[[], datetime] = utc_now,
) -> int:
    """
    Run ``status repo`` for parsed ``args``; print its first line and records.

    ``--json`` prints one JSON object per line instead, the first line's first.
    Returns the report's exit code.
    Raises ValueError for refused input: a refused flag, a standalone repository,
    or a member that cannot be resolved.
    """
    raise NotImplementedError


def run_apply_repo(
    args: argparse.Namespace,
    *,
    run: forge.Run = forge.run,
    git: forge.Run = forge.run,
    exec_: reconcile.Exec = reconcile.run_script,
    stamp_with: Stamp = stamp,
    now: Callable[[], datetime] = utc_now,
    confirm: Confirm | None = None,
) -> int:
    """
    Run ``apply repo`` for parsed ``args``; print each phase as it is ready.

    ``confirm`` None asks at this terminal when there is one (``terminal_confirm``).
    Returns the exit code ``apply_repo`` returns.
    Raises ValueError for refused input, as ``run_status_repo``,
    and for uncommitted config.
    """
    raise NotImplementedError


def run_init_repo(
    args: argparse.Namespace,
    *,
    run: forge.Run = forge.run,
    git: forge.Run = forge.run,
    ask: Ask = input,
) -> int:
    """
    Run the ``init repo`` wizard for parsed ``args``; print its last screen.

    Returns 0. Raises ValueError for refused input.
    """
    raise NotImplementedError
