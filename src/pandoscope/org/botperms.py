"""
Whether the org's existing release bot holds the permissions ``org.yml`` names.

``apply org`` reads the app (``GET /apps/<slug>``) and, for each permission that is
missing or below the level ``org.yml`` names, tells the owner where to set it
and that an org owner then accepts it on the installation.
No API changes an app's permissions: setting them stays a person's step.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from pandoscope.org.forge import Run


@dataclass(frozen=True)
class Gap:
    """A permission ``org.yml`` names at ``level`` that the app holds below it."""

    name: str
    level: str
    held: str | None


def held_by(slug: str, run: Run) -> dict[str, str]:
    """
    Return the permissions the GitHub App ``slug`` holds, by name.

    Raises RuntimeError when the forge does not answer for the app,
    and ValueError when its answer carries no permissions.
    """
    raise NotImplementedError


def gaps(wanted: Mapping[str, str], held: Mapping[str, str]) -> list[Gap]:
    """Return each permission of ``wanted`` that ``held`` lacks or holds below it."""
    raise NotImplementedError


def gap_block(org: str, slug: str, found: list[Gap]) -> str:
    """
    Return the lines that tell ``org``'s owner how to give the app ``slug`` ``found``.

    Each permission with the level to set, the app's permissions page,
    the owner's acceptance on the org's installations page,
    and that ``apply org`` checks again on its next run.
    """
    raise NotImplementedError


def report(org: str, slug: str, wanted: Mapping[str, str], run: Run) -> str | None:
    """
    Return what ``apply org`` says about the app ``slug``'s permissions, or None.

    None when it holds every permission of ``wanted`` at its level;
    the ``gap_block`` when it lacks some;
    a line saying the check could not run when the forge does not answer.
    """
    raise NotImplementedError
