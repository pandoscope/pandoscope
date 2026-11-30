"""
``init repo``: the wizard for a new member repository (#77).

It changes nothing on the forge. It asks only what cannot be derived,
writes the entry into the org file ``org.yml`` of the config checkout,
shows what the repository would get, and ends with the ``apply`` command.
An org without an org file gets its first one, listing every repository
of the org's live listing, so no command reads a partial file as the whole org.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pandoscope.org.forge import Run

Ask = Callable[[str], str]


@dataclass(frozen=True)
class Given:
    """
    What the caller answered with flags; None asks for it.

    ``private`` None asks for the visibility;
    ``approvers`` empty asks for them when the org file names none.
    """

    name: str | None = None
    kind: str | None = None
    store: str | None = None
    purpose: str | None = None
    private: bool | None = None
    agent: str | None = None
    approvers: list[str] = field(default_factory=list)


def existing_entries(
    org: str, meta: Path, run: Run, ask: Ask
) -> list[dict[str, object]]:
    """
    Return an org file entry for every repository of ``org``'s live listing.

    Each entry's fields are derived where the forge holds them:
    the purpose from the description, the visibility,
    the kind from the stamp's ``.copier-answers.agentic.yml`` (``plain`` without one),
    and ``direct_pushes`` from a ``protect-main`` entry of the confs that leaves it out.
    The fields that cannot be derived are listed on one screen, then asked.
    Raises what ``run`` raises.
    """
    raise NotImplementedError


def write_entry(
    meta: Path,
    org: str,
    given: Given,
    *,
    run: Run,
    ask: Ask,
) -> str:
    """
    Write the new entry ``given`` and ``ask`` describe into ``meta``'s org file.

    Returns the new repository's name.
    Without an org file, the first one lists ``existing_entries`` too,
    with the agent and approvers asked.
    Raises ValueError, leaving the file as it was, for a name the org file lists,
    a kind outside the kinds, or a file ``read_plan`` refuses.
    """
    raise NotImplementedError
