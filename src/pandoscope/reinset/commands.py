"""The composer's commands: ``pandoscope compose`` and ``pandoscope restore-skill``."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from pandoscope.reinset.compose import Composition, compose, declare
from pandoscope.reinset.detect import detect
from pandoscope.reinset.restore import RestoreError, restore_skill
from pandoscope.reinset.role import RoleRefused

# `pandoscope compose --declare` exits with this code when the role line
# sets nothing. meta's prompt hook reads it (environment/hooks/role-gate-prompt.sh).
DECLARATION_REFUSED = 3


def add_compose_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``compose``, which the session's hooks run, and ``restore-skill``."""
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
    # DECISION:IFACE — pandoscope#127 adds `compose --force` and
    # `restore-skill <backup>`. pandoscope/meta's hooks call them: the prompt
    # hook throws the switch for the principal, the no-role gate opens the
    # restore command and nothing else.
    compose_parser.add_argument(
        "--force",
        action="store_true",
        help=(
            "the principal's safety switch (pandoscope#127): set aside every "
            "target the composer does not manage and compose over it"
        ),
    )
    restore_parser = subparsers.add_parser(
        "restore-skill",
        help=(
            "restore a composed skill directory from a backup that carries the "
            "composer's marker (pandoscope#127)"
        ),
    )
    restore_parser.add_argument(
        "--session-root",
        default=None,
        help=(
            "directory holding the session's clones, whose skill sources the "
            "backup must match (default: $SESSION_ROOT, else .)"
        ),
    )
    restore_parser.add_argument("backup", help="the backup of the composed directory")


def run_compose_command(args: argparse.Namespace) -> int:
    """
    Run ``compose`` as ``args`` names it; print the render; return the exit code.

    Returns 0 on a composition, with or without a role.
    Returns ``DECLARATION_REFUSED`` and prints the reason
    when the role line of ``--declare`` sets nothing.
    """
    if args.declare is None:
        print(run_compose(args.session_root, force=args.force).render_text, end="")
        return 0
    try:
        composition = run_declare(args.declare, args.session_root, force=args.force)
    except RoleRefused as refusal:
        print(f"ROLE LINE REFUSED: {refusal}")
        return DECLARATION_REFUSED
    print(composition.render_text, end="")
    return 0


def run_compose(session_root: str | None, *, force: bool = False) -> Composition:
    """
    Compose from the process environment.

    ``session_root`` falls back to ``$SESSION_ROOT``, then the working
    directory. Returns the composition. Raises what the composer raises.
    """
    root, path_dirs = _session(session_root)
    return compose(os.environ, root, Path.home(), path_dirs, force=force)


def run_declare(
    role: str, session_root: str | None, *, force: bool = False
) -> Composition:
    """
    Compose ``role`` for a role line, from the process environment.

    ``session_root`` resolves as in ``run_compose``. Returns the composition.
    Raises RoleRefused, with nothing changed, when the line sets nothing.
    """
    root, path_dirs = _session(session_root)
    return declare(role, os.environ, root, Path.home(), path_dirs, force=force)


def run_restore(backup: str, session_root: str | None = None) -> int:
    """
    Restore the composed skill directory ``backup`` under the home directory.

    ``session_root`` resolves as in ``run_compose``;
    the backup must match a skill source of its clones.
    Prints what changed and returns 0.
    Prints the refusal and returns 2 when ``backup`` is no composed directory.
    """
    source = Path(backup)
    root, path_dirs = _session(session_root)
    repos = detect(os.environ, root, Path.home(), path_dirs)["repos"]
    try:
        restored = restore_skill(source, Path.home(), root, repos)
    except RestoreError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"restored {restored.target} from {source}")
    if restored.aside is not None:
        print(f"the directory that stood there is set aside at {restored.aside}")
    print(
        "The session still has no role: the principal sets it again "
        "with the role line, or the next SessionStart composes it."
    )
    return 0


def _session(session_root: str | None) -> tuple[Path, list[Path]]:
    root = Path(session_root or os.environ.get("SESSION_ROOT") or ".").resolve()
    path_dirs = [Path(entry) for entry in os.environ.get("PATH", "").split(os.pathsep)]
    return root, path_dirs
