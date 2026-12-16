"""
The paragraph a skill brings to the role file of every role that loads it (#167).

A skill that brings a paragraph has the file ``role-paragraph.md`` in its folder.
The file's body is the paragraph.
Its front matter may name it with a ``title``,
and may list ``except_roles``: the roles whose role file does not get it.
The composer puts the paragraph into the prose of the role's profile,
at the profile's slot ``{paragraph: <skill>}``, or after the prose when there is none,
under a comment that names the file it came from.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

from pandoscope.reinset.clone_head import CloneHead, NoCommit, clone_head
from pandoscope.reinset.profiles import Profile

PARAGRAPH_FILE = "role-paragraph.md"
# DECISION: a title may name the paragraph. markdownlint reads a front matter
# title as the file's first heading (MD041), which the paragraph cannot carry.
# The composer leaves the title out of the role file.
FRONT_MATTER_KEYS = frozenset({"title", "except_roles"})
FENCE = "---\n"
CLOSING_FENCE = "\n---\n"
# A slot stands on a line of its own; its indent becomes the paragraph's.
SLOT = re.compile(r"(?P<indent> *)\{paragraph: (?P<skill>[^\s{}]+)\}")


class SkillParagraphError(Exception):
    """A paragraph file off its format, or a profile that cannot take its paragraphs."""


@dataclass(frozen=True)
class SkillParagraph:
    """A paragraph that the skill ``skill`` brings, read from ``path``."""

    skill: str
    path: Path
    text: str
    except_roles: tuple[str, ...]


def read_paragraph(skill: str, source: Path) -> SkillParagraph | None:
    """
    Return the paragraph of the skill ``skill`` whose folder is ``source``.

    Returns None when the folder has no ``role-paragraph.md``:
    most skills bring no paragraph.
    Otherwise returns the paragraph with its surrounding blank lines stripped,
    and the roles its front matter excepts, or none without front matter.
    A ``title`` in the front matter stays out of the paragraph.
    Raises SkillParagraphError, naming the file, when the front matter has no
    closing fence, is not a mapping, has a key besides ``title`` and ``except_roles``,
    or lists ``except_roles`` as anything but a list of names;
    and when the body is empty or holds more than one paragraph.
    """
    path = source / PARAGRAPH_FILE
    if not path.is_file():
        return None
    front, body = _split_front_matter(path)
    unknown = sorted(str(key) for key in front if key not in FRONT_MATTER_KEYS)
    if unknown:
        msg = (
            f"{path}: the front matter knows only title and except_roles, not {unknown}"
        )
        raise SkillParagraphError(msg)
    roles = front.get("except_roles", [])
    if not isinstance(roles, list) or not all(isinstance(r, str) for r in roles):
        msg = f"{path}: except_roles is a list of role names, not {roles!r}"
        raise SkillParagraphError(msg)
    text = body.strip()
    if not text:
        msg = f"{path} holds no paragraph"
        raise SkillParagraphError(msg)
    if any(not line.strip() for line in text.splitlines()):
        msg = f"{path} holds more than one paragraph; a skill brings one paragraph"
        raise SkillParagraphError(msg)
    return SkillParagraph(skill, path, text, tuple(roles))


def _split_front_matter(path: Path) -> tuple[dict[object, object], str]:
    """Return the front matter of the file at ``path`` and its body."""
    text = path.read_text()
    if not text.startswith(FENCE):
        return {}, text
    closing = text.find(CLOSING_FENCE, len(FENCE) - 1)
    if closing == -1:
        msg = f"{path}: the front matter has no closing line `---`"
        raise SkillParagraphError(msg)
    front = yaml.safe_load(text[len(FENCE) : closing]) or {}
    if not isinstance(front, dict):
        msg = f"{path}: the front matter is not a mapping: {front!r}"
        raise SkillParagraphError(msg)
    return front, text[closing + len(CLOSING_FENCE) :]


def bundle_paragraphs(
    profile: Profile, sources: Mapping[str, Path]
) -> list[SkillParagraph]:
    """
    Return the paragraphs that the skills of ``profile`` bring to its role.

    ``sources`` maps each skill of the profile to its folder.
    The paragraphs come in the order the profile lists its skills.
    A skill whose paragraph excepts the profile's role brings none.
    Raises SkillParagraphError when a skill of the profile has no source,
    and as ``read_paragraph`` does.
    """
    found: list[SkillParagraph] = []
    for name in profile.data.get("skills") or []:
        source = sources.get(str(name))
        if source is None:
            msg = f"the skill {name!r} of the profile {profile.path} has no source"
            raise SkillParagraphError(msg)
        paragraph = read_paragraph(str(name), source)
        if paragraph is not None and profile.role not in paragraph.except_roles:
            found.append(paragraph)
    return found


def place_paragraphs(
    profile: Profile,
    paragraphs: Sequence[SkillParagraph],
    sources: Mapping[str, Path],
) -> Profile:
    """
    Return ``profile`` with each paragraph placed in its prose.

    ``sources`` maps each skill of the profile to the folder
    its paragraph was read from.

    A paragraph takes the line of its skill's slot, at the slot's indent.
    A paragraph without a slot follows the prose as a paragraph of its own.
    Each paragraph opens with a comment that names its skill and its file.
    Returns ``profile`` itself when there is no paragraph and no slot,
    and otherwise a copy that differs in its prose alone.
    Raises SkillParagraphError, naming the profile,
    when its prose already holds the words of a paragraph,
    when a slot names a skill that brings this role no paragraph,
    and when two slots name one skill.
    """
    prose = str(profile.data.get("prose") or "")
    words = " ".join(prose.split())
    for paragraph in paragraphs:
        if " ".join(paragraph.text.split()) in words:
            msg = (
                f"the profile {profile.path} repeats the paragraph that the skill "
                f"{paragraph.skill!r} brings ({paragraph.path}); "
                f"leave it the slot {{paragraph: {paragraph.skill}}} instead"
            )
            raise SkillParagraphError(msg)
    by_skill = {paragraph.skill: paragraph for paragraph in paragraphs}
    placed: set[str] = set()
    lines: list[str] = []
    for line in prose.splitlines():
        slot = SLOT.fullmatch(line)
        if slot is None:
            lines.append(line)
            continue
        skill = slot["skill"]
        _check_slot(profile, skill, by_skill, placed, sources)
        placed.add(skill)
        lines += [slot["indent"] + part for part in _block(by_skill[skill])]
    rest = [paragraph for paragraph in paragraphs if paragraph.skill not in placed]
    if not placed and not rest:
        return profile
    while lines and not lines[-1].strip():
        lines.pop()
    for paragraph in rest:
        if lines:
            lines.append("")
        lines += _block(paragraph)
    data = {**profile.data, "prose": "\n".join(lines) + "\n"}
    return dataclasses.replace(profile, data=data)


def _check_slot(
    profile: Profile,
    skill: str,
    by_skill: Mapping[str, SkillParagraph],
    placed: set[str],
    sources: Mapping[str, Path],
) -> None:
    """
    Raise SkillParagraphError when the slot of ``skill`` has no one paragraph.

    An empty slot's error says why: what the skill's folder lacks,
    that the profile does not list the skill, with the next step for each,
    or that a listed skill has no source.
    """
    if skill not in by_skill:
        msg = (
            f"the profile {profile.path} leaves a slot {{paragraph: {skill}}}, "
            f"but {skill!r} brings no paragraph to the role {profile.role!r}"
        )
        source = sources.get(skill)
        listed = {str(name) for name in profile.data.get("skills") or []}
        if source is not None:
            msg += f": {_why_no_paragraph(source, profile.role)}"
        elif skill not in listed:
            msg += (
                f": the profile does not list the skill {skill!r}; "
                f"add {skill!r} to the profile's skills, or remove the slot"
            )
        else:
            msg += f": the skill {skill!r} of the profile has no source"
        raise SkillParagraphError(msg)
    if skill in placed:
        msg = f"the profile {profile.path} leaves a slot for {skill!r} twice"
        raise SkillParagraphError(msg)


def _why_no_paragraph(source: Path, role: str) -> str:
    """
    Say why the skill folder ``source`` brings ``role`` no paragraph, and what to do.

    Names the folder; the cause, a missing paragraph file or front matter that
    excepts ``role``; the commit checked out in the folder's clone, or what git
    said when it names no commit there or finds no clone;
    and the next step (pandoscope#172).
    Without git on PATH, it says the commit is unknown and why.
    """
    path = source / PARAGRAPH_FILE
    if path.is_file():
        cause = (
            f"in the skill folder {source}, "
            f"the front matter of {path} excepts the role {role!r}"
        )
    else:
        cause = f"the skill folder {source} holds no {PARAGRAPH_FILE}"
    try:
        head = clone_head(source)
    except FileNotFoundError:
        # DECISION:FALLBACK — missing: git, to look up the folder's clone and
        # its commit. In their place the error says the commit is unknown
        # because git is not on PATH, and still names the folder, the cause
        # and the next step. The session is told by this composer error.
        # Test (test_compose_paragraph.py):
        # test_without_git_on_path_an_empty_slot_still_names_folder_cause_and_step.
        return (
            f"{cause}; the commit of its clone is unknown: git is not on PATH; "
            "bring the clone that holds that folder up to date, "
            "then declare the role again"
        )
    if isinstance(head, CloneHead):
        return (
            f"{cause}; its clone {head.root} has the commit {head.commit} "
            "checked out; bring that clone up to date, then declare the role again"
        )
    if isinstance(head, NoCommit):
        return (
            f"{cause}; its clone {head.root} has no commit git can name "
            f"({head.complaint}); bring that clone up to date, "
            "then declare the role again"
        )
    return (
        f"{cause}; {source} is in no git clone ({head.complaint}); "
        "bring that folder up to date, then declare the role again"
    )


def _block(paragraph: SkillParagraph) -> list[str]:
    """The lines of ``paragraph``, under the comment that names its source."""
    note = f"<!-- from the {paragraph.skill} skill: {paragraph.path} -->"
    return [note, *paragraph.text.splitlines()]
