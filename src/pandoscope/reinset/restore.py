"""
Restore a composed skill directory from a backup (pandoscope#127).

A session whose composition failed on a skill directory
that the composer does not manage has no role,
and the no-role gate closes every tool but this command.
The command puts back a backup of the composed directory,
which carries the composer's marker,
so that the composer can run again and set the role.
It takes over nothing without such a backup and sets no role:
the safety switch that takes over any directory is ``pandoscope compose --force``,
which only the principal throws.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


class RestoreError(ValueError):
    """The backup is no composed skill directory; nothing changed."""


@dataclass
class Restored:
    """What one restore did. ``aside`` is None when nothing stood at ``target``."""

    target: Path
    aside: Path | None


def restore_skill(backup: Path, home: Path) -> Restored:
    """
    Copy ``backup`` to ``home/.claude/skills/<name>``; return what changed.

    ``<name>`` is the last part of the source that the backup's marker names.
    An unmanaged directory at the target moves aside first (``Aside.keep``);
    a composed one is replaced.
    Raises RestoreError, with nothing changed, when ``backup`` is no directory,
    carries no readable marker of the composer,
    names no skill in its marker,
    or is the target or lies inside it.
    """
    raise NotImplementedError
