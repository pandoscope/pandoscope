"""
Restore a composed skill directory from a backup (pandoscope#127).

A session whose composition failed on a skill directory
that the composer does not manage has no role,
and the no-role gate closes every tool but this command.
The command puts back a backup of the composed directory,
which carries the composer's marker
and matches, file for file, the skill source of the session that the marker names,
so that the composer can run again and set the role.
It takes over nothing without such a backup,
installs nothing that the session's sources do not hold, and sets no role:
the safety switch that takes over any directory is ``pandoscope compose --force``,
which only the principal throws.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from pandoscope.reinset.install import MANAGED_BY, MARKER_FILE, skill_layers
from pandoscope.reinset.takeover import Aside


class RestoreError(ValueError):
    """The backup is no composed skill directory; nothing changed."""


@dataclass
class Restored:
    """What one restore did. ``aside`` is None when nothing stood at ``target``."""

    target: Path
    aside: Path | None


def restore_skill(
    backup: Path, home: Path, session_root: Path, repos: list[dict[str, str]]
) -> Restored:
    """
    Copy ``backup`` to ``home/.claude/skills/<name>``; return what changed.

    ``<name>`` is the last part of the source that the backup's marker names.
    That source must be one that the composer searches for ``<name>``
    in the session at ``session_root`` with the clones ``repos``
    (``install.skill_layers``), and must hold a skill.
    Whatever stands at the target moves aside first (``Aside.keep``),
    composed or not, so the restore deletes nothing.
    Raises RestoreError, with nothing changed, when ``backup`` is no directory,
    carries no readable marker of the composer,
    names no skill in its marker,
    names a source that is no skill source of the session,
    differs from that source in any file but the marker,
    or is the target or lies inside it.
    """
    if not backup.is_dir():
        msg = f"the backup {backup} is no directory"
        raise RestoreError(msg)
    source = _marked_source(backup)
    target = home / ".claude" / "skills" / source.name
    if backup.resolve().is_relative_to(target.resolve()):
        msg = f"the backup {backup} is the target or lies inside it: {target}"
        raise RestoreError(msg)
    _check_source(backup, source, session_root, repos)
    aside: Path | None = None
    if target.exists():
        aside = Aside(home).keep(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(backup, target)
    return Restored(target, aside)


def _marked_source(backup: Path) -> Path:
    """
    Return the source that the marker of ``backup`` names.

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
    source = Path(str(marker.get("source") or ""))
    if source.name in ("", ".", ".."):
        msg = (
            f"the marker of the backup {backup} names no skill: "
            f"source {marker.get('source')!r}"
        )
        raise RestoreError(msg)
    return source


def _check_source(
    backup: Path, source: Path, session_root: Path, repos: list[dict[str, str]]
) -> None:
    """
    Check that ``backup`` is a composed copy of ``source``, a source of the session.

    Raises RestoreError when ``source`` is none of the places that the composer
    searches for its skill, holds no ``SKILL.md``,
    or differs from ``backup`` in any file but the marker.
    """
    # DECISION:SEC — the no-role gate opens this command to the model, and a
    # marker is text the model can write (finding 1 of
    # review_spec-fidelity_sonnet_pando129_1). So the restore installs only
    # what a source of the session holds: a backup that drifted from its
    # source is refused, and the principal's switch takes over instead.
    layers = [
        layer.resolve() for layer in skill_layers(source.name, session_root, repos)
    ]
    if source.resolve() not in layers or not (source / "SKILL.md").is_file():
        msg = (
            f"the backup {backup} names {source}, which is no skill source "
            f"of this session; the sources searched are "
            f"{', '.join(str(layer) for layer in layers)}"
        )
        raise RestoreError(msg)
    backup_files = _files(backup)
    source_files = _files(source)
    if backup_files != source_files:
        differing = sorted(
            path
            for path in backup_files.keys() | source_files.keys()
            if backup_files.get(path) != source_files.get(path)
        )
        msg = (
            f"the backup {backup} differs from its source {source} in "
            f"{', '.join(differing)}; the principal's safety switch "
            "`pandoscope compose --force` composes over the directory instead"
        )
        raise RestoreError(msg)


def _files(root: Path) -> dict[str, bytes]:
    """Every file below ``root`` but the marker, by relative path, byte for byte."""
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.relative_to(root) != Path(MARKER_FILE)
    }
