"""
Whether the org's existing release bot holds the permissions ``org.yml`` names.

``apply org`` reads the app (``GET /apps/<slug>``) and, for each permission that is
missing or below the level ``org.yml`` names, tells the owner where to set it
and that an org owner then accepts it on the installation.
No API changes an app's permissions: setting them stays a person's step.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import quote

from pandoscope.org.apppermissions import LEVELS, NAMES, RANK
from pandoscope.org.forge import Run
from pandoscope.org.member import ORG_FILE

RECHECK = "apply org checks again on its next run."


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
    and ValueError when its answer is not JSON or carries no permissions.
    """
    # DECISION:SEC — through gh, with the owner's token: GitHub answers
    # GET /apps/<slug> without a token for a public app only, and the
    # manifest flow makes the release bot private.
    text = run(["gh", "api", f"apps/{quote(slug, safe='')}"], None)
    try:
        answer = json.loads(text)
    except json.JSONDecodeError as error:
        msg = f"GitHub's answer for the app {slug} is not JSON ({error}): {text!r}"
        raise ValueError(msg) from error
    held = answer.get("permissions") if isinstance(answer, dict) else None
    if not isinstance(held, dict):
        msg = f"GitHub's answer for the app {slug} names no permissions: {answer!r}"
        raise ValueError(msg)
    return {str(name): str(level) for name, level in held.items()}


def installed(org: str, slug: str, run: Run) -> dict[str, str] | None:
    """
    Return the permissions ``org``'s installation of the app ``slug`` holds, by name.

    None when the app has no installation in ``org``.
    Raises RuntimeError when the forge does not answer for the org's installations,
    and ValueError when its answer cannot be read as them.
    """
    raise NotImplementedError


def gaps(wanted: Mapping[str, str], held: Mapping[str, str]) -> list[Gap]:
    """Return each permission of ``wanted`` that ``held`` lacks or holds below it."""
    found = []
    for name, level in wanted.items():
        now = held.get(name)
        if now is None or RANK.get(now, 0) < RANK[level]:
            found.append(Gap(name, level, now))
    return found


def gap_block(org: str, slug: str, found: list[Gap]) -> str:
    """
    Return the lines that tell ``org``'s owner how to give the app ``slug`` ``found``.

    Each permission with the level to set, the app's permissions page,
    the owner's acceptance on the org's installations page,
    and that ``apply org`` checks again on its next run.
    """
    owner = quote(org, safe="")
    page = f"https://github.com/organizations/{owner}/settings/apps/{slug}/permissions"
    installations = f"https://github.com/organizations/{owner}/settings/installations"
    lines = [
        f"the release bot {slug} lacks permissions {ORG_FILE} names;"
        " no API sets them, so a person sets them:"
    ]
    for gap in found:
        now = "No access" if gap.held is None else LEVELS.get(gap.held, gap.held)
        if gap.name in NAMES:
            section, label = NAMES[gap.name]
            lines.append(f"  {label}: {LEVELS[gap.level]} ({section}; now {now})")
        else:
            # DECISION:FALLBACK — missing: the label and section GitHub's
            # settings page shows a name outside apppermissions.NAMES under.
            # In its place: the name as org.yml writes it.
            # Told: the shape check's warning names the key and the missing label.
            # Test: test_the_block_prints_a_name_it_has_no_label_for_as_it_stands,
            # test_a_permission_the_list_does_not_know_passes_with_one_warning.
            lines.append(f"  {gap.name}: {LEVELS[gap.level]} (now {now})")
    lines.append(f"set each at {page} and save;")
    lines.append(
        f"then an owner of {org} accepts the new permissions"
        f" on the app's installation at {installations};"
    )
    lines.append(RECHECK)
    return "\n".join(lines)


def report(org: str, slug: str, wanted: Mapping[str, str], run: Run) -> str | None:
    """
    Return what ``apply org`` says about the app ``slug``'s permissions, or None.

    None when it holds every permission of ``wanted`` at its level;
    the ``gap_block`` when it lacks some;
    a line saying the check could not run when the forge does not answer,
    or answers with anything that cannot be read as the app's permissions.
    """
    try:
        held = held_by(slug, run)
    except (RuntimeError, ValueError) as error:
        # DECISION:FALLBACK — missing: the forge's answer for the app
        # (deleted, renamed, or a token that may not read it),
        # or an answer that cannot be read as its permissions.
        # In its place: apply goes on unchecked, as it would without the gap.
        # Told: this line on stderr, with the forge's error or the answer.
        # Test: test_an_app_the_forge_does_not_answer_for_is_said_unchecked*,
        # test_an_answer_that_names_no_permissions_is_said_unchecked*.
        return (
            f"could not check the permissions of the release bot {slug}"
            f" against {ORG_FILE}: {error}; {RECHECK}"
        )
    found = gaps(wanted, held)
    return gap_block(org, slug, found) if found else None
