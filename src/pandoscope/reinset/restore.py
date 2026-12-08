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

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from pandoscope.reinset.install import MANAGED_BY, MARKER_FILE
from pandoscope.reinset.takeover import Aside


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
    if not backup.is_dir():
        msg = f"the backup {backup} is no directory"
        raise RestoreError(msg)
    name = _skill_name(backup)
    target = home / ".claude" / "skills" / name
    if backup.resolve().is_relative_to(target.resolve()):
        msg = f"the backup {backup} is the target or lies inside it: {target}"
        raise RestoreError(msg)
    aside: Path | None = None
    if target.exists() and not (target / MARKER_FILE).is_file():
        aside = Aside(home).keep(target)
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(backup, target)
    return Restored(target, aside)


def _skill_name(backup: Path) -> str:
    """
    Return the skill that the marker of ``backup`` names.

    Raises RestoreError when the marker is missing, does not parse
    as a mapping, names another writer, or names no skill in its source.
    """
    marker_path = backup / MARKER_FILE
    if not marker_path.is_file():
        msg = (
            f"the backup {backup} carries no marker {MARKER_FILE}, "
            "so the composer did not write it"
        )
        raise RestoreError(msg)
    text = marker_path.read_text()
    try:
        marker: Any = yaml.safe_load(text)
    except yaml.YAMLError as error:
        msg = f"the backup {backup} carries an unreadable marker: {error}"
        raise RestoreError(msg) from error
    if not isinstance(marker, dict):
        msg = f"the backup {backup} carries an unreadable marker: {text!r}"
        raise RestoreError(msg)
    if marker.get("managedBy") != MANAGED_BY:
        msg = (
            f"the backup {backup} is not managed by {MANAGED_BY}: "
            f"its marker names {marker.get('managedBy')!r}"
        )
        raise RestoreError(msg)
    # DECISION:SEC — the no-role gate opens this command to the model, so it
    # trusts the marker no further than a plain directory name: a source
    # ending in ".." or "/" names no skill and writes nothing.
    name = Path(str(marker.get("source") or "")).name
    if name in ("", ".", ".."):
        msg = (
            f"the marker of the backup {backup} names no skill: "
            f"source {marker.get('source')!r}"
        )
        raise RestoreError(msg)
    return name
