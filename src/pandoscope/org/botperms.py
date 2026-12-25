"""
Whether the org's existing release bot holds the permissions ``org.yml`` names.

An app's permissions live in two places: the app holds what it requests,
and its installation in the org holds what an owner has accepted of that (#186).
Every installation token asks against the installation's.
``apply org`` reads the app (``GET /apps/<slug>``) and, for each permission that is
missing or below the level ``org.yml`` names, tells the owner where to set it
and that an org owner then accepts it on the installation.
It then reads the org's installations (``GET /orgs/<org>/installations``)
and, for each permission the app holds but the installation does not,
tells the owner that it waits for their acceptance.
No API changes an app's permissions or accepts them: both stay a person's steps.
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
    text = run(
        ["gh", "api", "--paginate", "--slurp", f"{_listing(org)}?per_page=100"], None
    )
    try:
        pages = json.loads(text)
    except json.JSONDecodeError as error:
        msg = f"GitHub's answer for the installations in {org} is not JSON ({error})"
        raise ValueError(f"{msg}: {text!r}") from error
    if not isinstance(pages, list) or not all(
        isinstance(page, dict) and isinstance(page.get("installations"), list)
        for page in pages
    ):
        msg = f"GitHub's answer for the installations in {org} lists none: {pages!r}"
        raise ValueError(msg)
    for page in pages:
        for item in page["installations"]:
            if not isinstance(item, dict) or item.get("app_slug") != slug:
                continue
            held = item.get("permissions")
            if not isinstance(held, dict):
                msg = f"the installation of {slug} in {org} names no permissions"
                raise ValueError(f"{msg}: {item!r}")
            return {str(name): str(level) for name, level in held.items()}
    return None


def _listing(org: str) -> str:
    """The path of ``org``'s app installations, as an org owner reads them."""
    return f"orgs/{quote(org, safe='')}/installations"


def _installations_page(org: str) -> str:
    """The page that lists ``org``'s installed apps, where an owner accepts."""
    return (
        f"https://github.com/organizations/{quote(org, safe='')}/settings/installations"
    )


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
    installations = _installations_page(org)
    lines = [
        f"the release bot {slug} lacks permissions {ORG_FILE} names;"
        " no API sets them, so a person sets them:"
    ]
    lines.extend(_line(gap, "now") for gap in found)
    lines.append(f"set each at {page} and save;")
    lines.append(
        f"then an owner of {org} accepts the new permissions"
        f" on the app's installation at {installations};"
    )
    lines.append(RECHECK)
    return "\n".join(lines)


def _line(gap: Gap, holder: str) -> str:
    """One permission of a block: its label, the level to set, what ``holder`` has."""
    now = "No access" if gap.held is None else LEVELS.get(gap.held, gap.held)
    if gap.name in NAMES:
        section, label = NAMES[gap.name]
        return f"  {label}: {LEVELS[gap.level]} ({section}; {holder} {now})"
    # DECISION:FALLBACK — missing: the label and section GitHub's
    # settings page shows a name outside apppermissions.NAMES under.
    # In its place: the name as org.yml writes it.
    # Told: the shape check's warning names the key and the missing label.
    # Test: test_the_block_prints_a_name_it_has_no_label_for_as_it_stands,
    # test_a_permission_the_list_does_not_know_passes_with_one_warning.
    return f"  {gap.name}: {LEVELS[gap.level]} ({holder} {now})"


def acceptance_block(org: str, slug: str, found: list[Gap]) -> str:
    """
    Return the lines that tell ``org``'s owner to accept ``found`` for the app ``slug``.

    Each permission the app holds and its installation holds below the level
    ``org.yml`` names, the release bot's entry on the org's installations page,
    and that ``apply org`` checks again on its next run.
    """
    lines = [
        f"the release bot {slug} holds permissions {ORG_FILE} names that wait"
        f" for an owner's acceptance on its installation in {org}:"
    ]
    lines.extend(_line(gap, "the installation now") for gap in found)
    lines.append(
        f"an owner of {org} accepts them on the entry of {slug}"
        f" at {_installations_page(org)};"
    )
    lines.append(RECHECK)
    return "\n".join(lines)


def _one_line(error: Exception) -> str:
    """``error``'s message on one line, each run of whitespace folded to a space."""
    return " ".join(str(error).split())


def _installation_report(
    org: str, slug: str, wanted: Mapping[str, str], lacking: set[str], run: Run
) -> str | None:
    """
    Return what ``apply org`` says about ``org``'s installation of the app, or None.

    None when it holds every permission of ``wanted`` the app holds;
    the ``acceptance_block`` for those it does not, leaving out ``lacking``,
    the names the app's own block already tells the owner to set and accept;
    one line when the app has no installation in ``org``,
    and one line saying the check could not run when the forge does not answer,
    or answers with anything that cannot be read as the installation's permissions.
    """
    try:
        accepted = installed(org, slug, run)
    except (RuntimeError, ValueError) as error:
        # DECISION:FALLBACK — missing: the forge's answer for the org's
        # installations (a token that may not list them), or an answer that
        # cannot be read as the release bot's installation and its permissions.
        # In its place: apply goes on unchecked, as it would without the gap.
        # Told: this line on stderr, with the forge's error or the answer.
        # Test: test_an_unreadable_installation_listing_is_said_unchecked_in_one_line,
        # test_a_refused_installation_listing_is_one_line_and_changes_nothing_else.
        why = _one_line(error)
        return (
            f"could not check the installation of the release bot {slug} in {org}"
            f" against {ORG_FILE}: {why}; {RECHECK}"
        )
    if accepted is None:
        return (
            f"the release bot {slug} has no installation in {org}, so it holds none"
            f" of the permissions {ORG_FILE} names there: an owner of {org}"
            f" installs it, and finds it at {_installations_page(org)}; {RECHECK}"
        )
    waiting = [gap for gap in gaps(wanted, accepted) if gap.name not in lacking]
    return acceptance_block(org, slug, waiting) if waiting else None


def report(org: str, slug: str, wanted: Mapping[str, str], run: Run) -> str | None:
    """
    Return what ``apply org`` says about the app ``slug``'s permissions, or None.

    None when it holds every permission of ``wanted`` at its level;
    the ``gap_block`` when it lacks some;
    one line saying the check could not run when the forge does not answer,
    or answers with anything that cannot be read as the app's permissions.
    Where the app was read, what ``_installation_report`` says follows.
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
        why = _one_line(error)
        return (
            f"could not check the permissions of the release bot {slug}"
            f" against {ORG_FILE}: {why}; {RECHECK}"
        )
    found = gaps(wanted, held)
    said = [gap_block(org, slug, found)] if found else []
    lacking = {gap.name for gap in found}
    installation = _installation_report(org, slug, wanted, lacking, run)
    if installation is not None:
        said.append(installation)
    return "\n".join(said) or None
