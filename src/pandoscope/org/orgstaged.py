"""
The reader of a staged selection: the changes of the plan its snapshots stage (#138).

The owner stages parts of the projected snapshots (``orgproject``), with
``git add -p`` or by other means. A change is chosen where the index holds the
value the plan projects, and left out where it holds the value the projection
started from. Anything else is a problem, named by its file, section and key:
a value staged in part, a staged value the plan does not make, a staged
snapshot that is no mapping.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from pandoscope.org import snapshot
from pandoscope.org.forge import Run
from pandoscope.org.orgproject import STAMPED, TAKEN, Change

# The keys of a snapshot that describe the file, not live: never chosen.
DESCRIBING = (TAKEN, "excluded")
# How git says a path is not in the commit or the index it was asked for.
NOT_THERE = ("does not exist", "exists on disk, but not in")


def path_of(name: str) -> str:
    """The snapshot of ``name`` relative to the config checkout."""
    return f"{snapshot.SNAPSHOT_DIR}/{name}.yml"


def staged_selection(
    meta: Path,
    git: Run,
    bases: dict[str, dict[str, Any] | None],
    changes: list[Change],
) -> tuple[list[Change], list[str]]:
    """
    Return the changes the index of ``meta`` stages, and every problem with it.

    ``bases`` maps each snapshot's name to what its projection started from;
    a snapshot the index does not hold, or holds empty (``git add -N``), stages
    nothing. Raises what ``git`` raises for anything but a path it lacks.
    """
    chosen: list[Change] = []
    problems: list[str] = []
    for name, base in bases.items():
        path = path_of(name)
        index, problem = _staged(meta, path, git)
        if problem:
            problems.append(problem)
            continue
        if index is None:
            continue
        mine = [change for change in changes if change.name == name]
        for change in mine:
            state = _chosen(change, base, index, path)
            if isinstance(state, str):
                problems.append(state)
            elif state:
                chosen.append(change)
        planned = {(change.section, change.key) for change in mine}
        problems += [
            f"{path} {section} {key}: staged, but the plan makes no such change"
            for section, key in _differences(base, index)
            if (section, key) not in planned
        ]
    return chosen, problems


def _staged(meta: Path, path: str, git: Run) -> tuple[dict[str, Any] | None, str]:
    """The index's snapshot at ``path``, or None; and why it cannot be read."""
    try:
        text = git(["git", "-C", str(meta), "show", f":{path}"], None)
    except RuntimeError as error:
        if not any(said in str(error) for said in NOT_THERE):
            raise
        return None, ""
    if not text.strip():
        return None, ""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        first = str(error).splitlines()[0]
        return None, f"{path} as staged is no YAML ({first}): stage whole hunks"
    if not isinstance(data, dict):
        return None, f"{path} as staged holds no mapping"
    return data, ""


def _chosen(
    change: Change, base: dict[str, Any] | None, index: dict[str, Any], path: str
) -> bool | str:
    """Whether ``index`` stages ``change``; a problem's words where it stages part."""
    if change.section == TAKEN:
        steps, before = _steps(index), _steps(base)
        return STAMPED in steps and steps != before
    if change.section == "present":
        return bool(index.get("present")) and not bool((base or {}).get("present"))
    if change.section == "apps":
        return change.key in _apps(index) and change.key not in _apps(base)
    staged, before = _at(index, change), _at(base, change)
    if staged == before:
        return False
    if staged == change.value:
        return True
    return (
        f"{path} {change.section} {change.key}: staged as {staged!r}, neither"
        f" {before!r} as committed nor {change.value!r} as planned:"
        " stage all of its lines or none"
    )


def _steps(data: dict[str, Any] | None) -> list[Any]:
    taken = (data or {}).get(TAKEN)
    return list(taken.get("steps") or []) if isinstance(taken, dict) else []


def _apps(data: dict[str, Any] | None) -> list[Any]:
    apps = (data or {}).get("apps")
    return apps if isinstance(apps, list) else []


def _at(data: dict[str, Any] | None, change: Change) -> Any:
    section = (data or {}).get(change.section)
    return section.get(change.key) if isinstance(section, dict) else None


def _differences(
    base: dict[str, Any] | None, index: dict[str, Any]
) -> list[tuple[str, str]]:
    """Each section and key ``index`` changes of ``base``, the file's own aside."""
    before = base or {}
    found: list[tuple[str, str]] = []
    for section in sorted(set(before) | set(index)):
        old, new = before.get(section), index.get(section)
        if section in DESCRIBING or old == new:
            continue
        if section == "present":
            if bool(old) != bool(new):
                found.append(("present", "present"))
        elif isinstance(old, list) and isinstance(new, list):
            found += [(section, str(key)) for key in sorted({*old} ^ {*new}, key=str)]
        elif isinstance(old, dict | None) and isinstance(new, dict | None):
            old, new = old or {}, new or {}
            keys = sorted(set(old) | set(new))
            found += [(section, k) for k in keys if old.get(k) != new.get(k)]
        else:
            found.append((section, section))
    return found
