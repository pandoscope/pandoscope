"""
Install the role's bundle: the profile's skills, rendered into ~/.claude/skills.

The profile names the skills,
and this step puts them where the harness reads them (skills#179 §4).
Each installed skill is a render, like CLAUDE.md.
The step copies it whole from its source and marks the copy.
The next pass replaces a marked copy whole.
A directory without the marker is never touched,
unless the principal's safety switch takes it over (pandoscope#127).
A session without a role installs nothing
and removes what an earlier role left (meta#195).
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from pandoscope.reinset.profiles import Profile
from pandoscope.reinset.takeover import Aside

MARKER_FILE = ".pandoscope-compose"
MANAGED_BY = "pandoscope compose"
META_OVERRIDE = Path("meta") / "reinset" / "skills"
SKILLS_SLUG = "skills"
SKILLS_LAYERS = ("original", "derived")
VENDORED = Path(".agents") / "skills"


@dataclass
class InstallReport:
    """What one install pass did."""

    installed: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    taken_over: list[dict[str, str]] = field(default_factory=list)


def skill_layers(
    name: str, session_root: Path, repos: list[dict[str, Any]]
) -> list[Path]:
    """Candidate source directories for ``name``, highest precedence first."""
    layers = [session_root / META_OVERRIDE / name]
    clones = [Path(repo["path"]) for repo in repos]
    for repo in repos:
        # The skills clone declares kind code (measured 2026-09-24),
        # so its slug identifies it, not its kind.
        if repo.get("slug") == SKILLS_SLUG:
            layers += [Path(repo["path"]) / layer / name for layer in SKILLS_LAYERS]
    layers += [clone / VENDORED / name for clone in clones]
    return layers


def find_skill(
    name: str, session_root: Path, repos: list[dict[str, Any]]
) -> Path | None:
    """Return the source directory for ``name``, or None when no layer has it."""
    for candidate in skill_layers(name, session_root, repos):
        if (candidate / "SKILL.md").is_file():
            return candidate
    return None


def _managed(target: Path) -> bool:
    return (target / MARKER_FILE).is_file()


def _copy(source: Path, target: Path, profile: Profile) -> None:
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    for script in target.rglob("*.sh"):
        script.chmod(script.stat().st_mode | 0o111)
    marker = {
        "managedBy": MANAGED_BY,
        "role": profile.role,
        "layer": profile.layer,
        "source": str(source),
    }
    (target / MARKER_FILE).write_text(yaml.safe_dump(marker, sort_keys=False))


def install_bundle(
    profile: Profile | None,
    session_root: Path,
    home: Path,
    repos: list[dict[str, Any]],
    *,
    prune: bool,
    take_over: Aside | None = None,
) -> InstallReport:
    """
    Render the profile's skills into ``home/.claude/skills`` and return the report.

    Without a profile, the session has no role and names no skill.

    A skill with no source is an error in the report, and the step skips it.
    So is a target directory without the marker,
    unless ``take_over`` is given: the principal's safety switch
    (pandoscope#127) sets such a directory aside with ``take_over.keep``,
    records it in the report's ``taken_over``, and installs over it.
    Nothing raises but ``take_over.keep``.
    With ``prune``, the step removes every marked directory
    that the profile does not name.
    """
    report = InstallReport()
    skills_dir = home / ".claude" / "skills"
    wanted: list[str] = []
    if profile is not None:
        wanted = [str(name) for name in profile.data.get("skills") or []]
        _install_skills(
            profile, wanted, session_root, repos, skills_dir, report, take_over
        )
    if prune and skills_dir.is_dir():
        for entry in sorted(skills_dir.iterdir()):
            if entry.is_dir() and _managed(entry) and entry.name not in wanted:
                shutil.rmtree(entry)
                report.removed.append(entry.name)
    return report


def _install_skills(
    profile: Profile,
    wanted: list[str],
    session_root: Path,
    repos: list[dict[str, Any]],
    skills_dir: Path,
    report: InstallReport,
    take_over: Aside | None,
) -> None:
    """Copy each skill in ``wanted`` into ``skills_dir``; add to ``report``."""
    for name in wanted:
        source = find_skill(name, session_root, repos)
        if source is None:
            searched = ", ".join(
                str(p) for p in skill_layers(name, session_root, repos)
            )
            report.errors.append(f"skill {name!r} has no source; searched {searched}")
            continue
        target = skills_dir / name
        if target.exists() and not _managed(target) and take_over is not None:
            aside = take_over.keep(target)
            report.taken_over.append({"target": str(target), "aside": str(aside)})
        if target.exists() and not _managed(target):
            report.errors.append(
                f"{target} exists and is not managed by pandoscope compose "
                "— not overwriting; restore its composed copy with "
                "`pandoscope restore-skill <backup>`, "
                "or the principal throws the safety switch "
                "`pandoscope compose --force`"
            )
            continue
        _copy(source, target, profile)
        report.installed.append(name)


def remove_bundle(home: Path) -> list[str]:
    """
    Remove every marked skill directory under ``home/.claude/skills``.

    Returns the removed names, sorted. A directory without the marker stays.
    """
    skills_dir = home / ".claude" / "skills"
    removed: list[str] = []
    if not skills_dir.is_dir():
        return removed
    for entry in sorted(skills_dir.iterdir()):
        if entry.is_dir() and _managed(entry):
            shutil.rmtree(entry)
            removed.append(entry.name)
    return removed
