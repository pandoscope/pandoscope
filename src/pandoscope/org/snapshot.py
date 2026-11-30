"""
The snapshot: the last observed state of a repository on the forge (#77, ruling 7).

One file per repository in the config checkout, ``snapshot/<repo>.yml``,
committed to git and written only by the tool.
It holds what can be configured about a repository in general,
not only what config manages today;
fields that cannot be configured stay out, and the file names them.
It never holds a secret's value or a hash of one.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pandoscope.org.forge import Run

SNAPSHOT_DIR = "snapshot"
# The repository object's fields that can be configured (PATCH /repos/{owner}/{repo}).
SETTINGS_FIELDS = (
    "description",
    "homepage",
    "visibility",
    "default_branch",
    "has_issues",
    "has_projects",
    "has_wiki",
    "has_discussions",
    "is_template",
    "archived",
    "allow_merge_commit",
    "allow_squash_merge",
    "allow_rebase_merge",
    "allow_auto_merge",
    "allow_update_branch",
    "delete_branch_on_merge",
    "web_commit_signoff_required",
    "squash_merge_commit_title",
    "squash_merge_commit_message",
    "merge_commit_title",
    "merge_commit_message",
    "topics",
)
# The sections compared; ``taken`` and ``excluded`` describe the file itself.
SECTIONS = (
    "present",
    "settings",
    "variables",
    "secrets",
    "rulesets",
    "collaborators",
    "environments",
    "webhooks",
    "actions_permissions",
)


@dataclass(frozen=True)
class Difference:
    """One value that differs between two snapshots: section, key, both sides."""

    section: str
    key: str
    before: Any
    after: Any


def take(owner: str, name: str, run: Run) -> dict[str, Any]:
    """
    Read ``owner/name`` from the forge as a snapshot's sections.

    A repository the caller does not see is ``present: false`` and nothing else.
    A section the caller may not read holds ``unreadable:`` and the forge's reason.
    Secrets are their names and update times only.
    Raises what ``run`` raises for anything but a refused or absent read.
    """
    raise NotImplementedError


def path_of(meta: Path, name: str) -> Path:
    """Return where the snapshot of repository ``name`` lives in ``meta``."""
    raise NotImplementedError


def read(meta: Path, name: str) -> dict[str, Any] | None:
    """
    Return the snapshot of ``name`` in ``meta`` as the file holds it; None without one.

    Raises ValueError naming the file when it holds no mapping.
    """
    raise NotImplementedError


def write(
    meta: Path, name: str, observed: dict[str, Any], taken: dict[str, Any]
) -> Path:
    """
    Write ``observed`` as the snapshot of ``name``; ``taken`` says how it was taken.

    ``taken`` names ``by`` (``apply`` or ``refusal``), the ``config`` commit,
    ``at`` and the ``steps`` that ran. Returns the file's path.
    """
    raise NotImplementedError


def differences(
    before: dict[str, Any] | None, after: dict[str, Any]
) -> list[Difference]:
    """
    Return every value of ``SECTIONS`` that differs from ``before`` to ``after``.

    ``before`` None is a repository absent from the snapshot.
    Within a mapping section each key is its own difference;
    an unreadable section on either side is one difference of the whole section.
    """
    raise NotImplementedError
