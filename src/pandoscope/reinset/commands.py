"""The composer's commands: ``pandoscope compose``."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from pandoscope.reinset.compose import Composition, compose, declare
from pandoscope.reinset.role import RoleRefused

# `pandoscope compose --declare` exits with this code when the role line
# sets nothing. meta's prompt hook reads it (environment/hooks/role-gate-prompt.sh).
DECLARATION_REFUSED = 3


def add_compose_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``compose``, which a SessionStart hook and the prompt hook run."""
    compose_parser = subparsers.add_parser(
        "compose",
        help="compose the session reinset from a SessionStart hook (skills#179)",
    )
    compose_parser.add_argument(
        "--session-root",
        default=None,
        help="directory holding the session's clones (default: $SESSION_ROOT, else .)",
    )
    compose_parser.add_argument(
        "--declare",
        default=None,
        metavar="ROLE",
        help=(
            "compose ROLE for a role line in a prompt (meta#194); "
            f"exit {DECLARATION_REFUSED} and print the reason "
            "when the line sets nothing"
        ),
    )


def run_compose_command(args: argparse.Namespace) -> int:
    """
    Run ``compose`` as ``args`` names it; print the render; return the exit code.

    Returns 0 on a composition, with or without a role.
    Returns ``DECLARATION_REFUSED`` and prints the reason
    when the role line of ``--declare`` sets nothing.
    """
    if args.declare is None:
        print(run_compose(args.session_root).render_text, end="")
        return 0
    try:
        composition = run_declare(args.declare, args.session_root)
    except RoleRefused as refusal:
        print(f"ROLE LINE REFUSED: {refusal}")
        return DECLARATION_REFUSED
    print(composition.render_text, end="")
    return 0


def run_compose(session_root: str | None) -> Composition:
    """
    Compose from the process environment.

    ``session_root`` falls back to ``$SESSION_ROOT``, then the working
    directory. Returns the composition. Raises what the composer raises.
    """
    root, path_dirs = _session(session_root)
    return compose(os.environ, root, Path.home(), path_dirs)


def run_declare(role: str, session_root: str | None) -> Composition:
    """
    Compose ``role`` for a role line, from the process environment.

    ``session_root`` resolves as in ``run_compose``. Returns the composition.
    Raises RoleRefused, with nothing changed, when the line sets nothing.
    """
    root, path_dirs = _session(session_root)
    return declare(role, os.environ, root, Path.home(), path_dirs)


def _session(session_root: str | None) -> tuple[Path, list[Path]]:
    root = Path(session_root or os.environ.get("SESSION_ROOT") or ".").resolve()
    path_dirs = [Path(entry) for entry in os.environ.get("PATH", "").split(os.pathsep)]
    return root, path_dirs
