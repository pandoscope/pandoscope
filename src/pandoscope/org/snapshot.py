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

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from pandoscope.org import blockyaml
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
# What a section's read answers when the caller may not read it.
REFUSED = ("HTTP 403", "HTTP 404")
RULESET_FIELDS = ("target", "enforcement", "conditions", "rules", "bypass_actors")
HEADER = (
    "# The last observed state of repository {name} on the forge,"
    " written by pandoscope.\n"
    "# Commit it as it is; never edit it by hand (#77).\n"
)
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
    full = f"{owner}/{name}"
    try:
        found = json.loads(run(["gh", "api", f"repos/{full}"], None))
    except RuntimeError as error:
        if "HTTP 404" in str(error):
            return {"present": False}
        raise
    return {
        "present": True,
        "settings": {key: found[key] for key in SETTINGS_FIELDS if key in found},
        "variables": _section(run, full, _variables),
        "secrets": _section(run, full, _secrets),
        "rulesets": _section(run, full, _rulesets),
        "collaborators": _section(run, full, _collaborators),
        "environments": _section(run, full, _environments),
        "webhooks": _section(run, full, _webhooks),
        "actions_permissions": _section(run, full, _actions_permissions),
        "excluded": sorted(key for key in found if key not in SETTINGS_FIELDS),
    }


def path_of(meta: Path, name: str) -> Path:
    """Return where the snapshot of repository ``name`` lives in ``meta``."""
    return meta / SNAPSHOT_DIR / f"{name}.yml"


def read(meta: Path, name: str) -> dict[str, Any] | None:
    """
    Return the snapshot of ``name`` in ``meta`` as the file holds it; None without one.

    Raises ValueError naming the file when it holds no mapping.
    """
    path = path_of(meta, name)
    if not path.exists():
        return None
    data = yaml.safe_load(path.read_text())
    if not isinstance(data, dict):
        msg = f"snapshot {path} holds no mapping"
        raise ValueError(msg)
    return data


def committed(meta: Path, name: str, git: Run) -> dict[str, Any] | None:
    """
    Return the snapshot of ``name`` as the commit ``meta`` has checked out holds it.

    None when that commit holds none.
    Raises ValueError when it holds no mapping, and what ``git`` raises
    for anything but a path the commit lacks.
    """
    spec = f"HEAD:{SNAPSHOT_DIR}/{name}.yml"
    try:
        text = git(["git", "-C", str(meta), "show", spec], None)
    except RuntimeError as error:
        said = str(error)
        if "does not exist" not in said and "exists on disk, but not in" not in said:
            raise
        return None
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        msg = f"snapshot {spec} in {meta} holds no mapping"
        raise ValueError(msg)
    return data


def write(
    meta: Path, name: str, observed: dict[str, Any], taken: dict[str, Any]
) -> Path:
    """
    Write ``observed`` as the snapshot of ``name``; ``taken`` says how it was taken.

    ``taken`` names ``by`` (``apply`` or ``refusal``), the ``config`` commit,
    ``at`` and the ``steps`` that ran. Returns the file's path.
    """
    path = path_of(meta, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Finding 8 of the trial of #86: the config repository's yamllint wants
    # each list indented under its key, as the org file is written.
    body = blockyaml.dump({"taken": taken, **observed})
    path.write_text(HEADER.format(name=name) + body)
    return path


def differences(
    before: dict[str, Any] | None, after: dict[str, Any]
) -> list[Difference]:
    """
    Return every value of ``SECTIONS`` that differs from ``before`` to ``after``.

    ``before`` None is a repository absent from the snapshot.
    Within a mapping section each key is its own difference;
    an unreadable section on either side is one difference of the whole section.
    """
    was = bool(before and before.get("present"))
    now = bool(after.get("present"))
    if was != now:
        return [Difference("present", "present", was, now)]
    if before is None or not now:
        return []
    found: list[Difference] = []
    for section in SECTIONS[1:]:
        old, new = before.get(section), after.get(section)
        if old == new:
            continue
        if _keyed(old) and _keyed(new):
            assert isinstance(old, dict)  # noqa: S101 - narrowed by _keyed
            assert isinstance(new, dict)  # noqa: S101 - narrowed by _keyed
            found += [
                Difference(section, key, old.get(key), new.get(key))
                for key in sorted(set(old) | set(new))
                if old.get(key) != new.get(key)
            ]
        else:
            found.append(Difference(section, section, old, new))
    return found


class _Unreadable(Exception):
    """The forge refused a section's read; the message is its reason."""


def _keyed(value: object) -> bool:
    """Whether ``value`` is a readable section compared key by key."""
    return isinstance(value, dict) and "unreadable" not in value


def _section(run: Run, full: str, read: Any) -> Any:
    """Return what ``read`` reads of ``full``, or the reason the forge refused it."""
    try:
        return read(run, full)
    except _Unreadable as error:
        return {"unreadable": str(error)}


def _get(run: Run, path: str, *, pages: bool = True) -> Any:
    """
    Return the JSON the forge answers for ``path``: every page of a listing.

    Raises _Unreadable with the forge's reason when it refuses the read,
    and what ``run`` raises otherwise.
    """
    cmd = ["gh", "api", "--paginate", "--slurp", path] if pages else ["gh", "api", path]
    try:
        return json.loads(run(cmd, None))
    except RuntimeError as error:
        said = str(error)
        if not any(code in said for code in REFUSED):
            raise
        lines = [line.removeprefix("stderr:").strip() for line in said.splitlines()]
        raise _Unreadable(lines[-1]) from error


def _variables(run: Run, full: str) -> dict[str, Any]:
    pages = _get(run, f"repos/{full}/actions/variables?per_page=100")
    return {item["name"]: item["value"] for page in pages for item in page["variables"]}


def _secrets(run: Run, full: str) -> dict[str, Any]:
    # DECISION:SEC — a secret is its name and update time; the forge never
    # answers its value, and no hash of it is ever taken.
    pages = _get(run, f"repos/{full}/actions/secrets?per_page=100")
    return {
        item["name"]: {"updated_at": item["updated_at"]}
        for page in pages
        for item in page["secrets"]
    }


def _rulesets(run: Run, full: str) -> dict[str, Any]:
    pages = _get(run, f"repos/{full}/rulesets?per_page=100")
    found: dict[str, Any] = {}
    for page in pages:
        for item in page:
            detail = _get(run, f"repos/{full}/rulesets/{item['id']}", pages=False)
            found[item["name"]] = {key: detail.get(key) for key in RULESET_FIELDS}
    return found


def _collaborators(run: Run, full: str) -> dict[str, Any]:
    pages = _get(run, f"repos/{full}/collaborators?affiliation=direct&per_page=100")
    return {item["login"]: item["role_name"] for page in pages for item in page}


def _environments(run: Run, full: str) -> dict[str, Any]:
    pages = _get(run, f"repos/{full}/environments?per_page=100")
    return {
        item["name"]: {
            "protection_rules": [rule["type"] for rule in item["protection_rules"]],
            "deployment_branch_policy": item.get("deployment_branch_policy"),
        }
        for page in pages
        for item in page["environments"]
    }


def _webhooks(run: Run, full: str) -> list[dict[str, Any]]:
    pages = _get(run, f"repos/{full}/hooks?per_page=100")
    hooks = [
        {
            "url": item["config"].get("url"),
            "content_type": item["config"].get("content_type"),
            "events": sorted(item["events"]),
            "active": item["active"],
        }
        for page in pages
        for item in page
    ]
    return sorted(hooks, key=lambda hook: str(hook["url"]))


def _actions_permissions(run: Run, full: str) -> dict[str, Any]:
    found: dict[str, Any] = _get(run, f"repos/{full}/actions/permissions", pages=False)
    return found
