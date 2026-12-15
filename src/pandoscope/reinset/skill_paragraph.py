"""
The paragraph a skill brings to the role file of every role that loads it (#167).

A skill that brings a paragraph has the file ``role-paragraph.md`` in its folder.
The file's body is the paragraph.
Its front matter may list ``except_roles``: the roles whose role file does not get it.
The composer puts the paragraph into the prose of the role's profile,
at the profile's slot ``{paragraph: <skill>}``, or after the prose when there is none,
under a comment that names the file it came from.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from pandoscope.reinset.profiles import Profile

PARAGRAPH_FILE = "role-paragraph.md"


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
    """Return the paragraph of the skill at ``source``, or None when it brings none."""
    raise NotImplementedError


def bundle_paragraphs(
    profile: Profile, sources: Mapping[str, Path]
) -> list[SkillParagraph]:
    """Return the paragraphs that the skills of ``profile`` bring to its role."""
    raise NotImplementedError


def place_paragraphs(profile: Profile, paragraphs: Sequence[SkillParagraph]) -> Profile:
    """Return ``profile`` with each paragraph placed in its prose."""
    raise NotImplementedError
