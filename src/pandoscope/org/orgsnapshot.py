"""
The org's snapshot: the last observed state of the org above its repositories.

``snapshot/org.yml`` beside each repository's ``snapshot/<repo>.yml``:
the forge plan, the org's Actions variables and secrets (names and update
times, never a value), and the apps installed on it.
``status org`` compares the forge with the committed file; ``apply org`` writes it.
"""

from __future__ import annotations

from typing import Any

import yaml

from pandoscope.org import blockyaml, snapshot
from pandoscope.org.forge import Run

NAME = "org"
SECTIONS = ("plan", "variables", "secrets", "apps")
HEADER = (
    "# The last observed state of org {org} above its repositories,"
    " written by pandoscope.\n"
    "# Commit it as it is; never edit it by hand.\n"
)


def take(org: str, run: Run) -> dict[str, Any]:
    """
    Read ``org``'s org-level state from the forge, one key per section.

    A section the caller may not read holds ``unreadable:`` and the forge's reason.
    Raises what ``run`` raises for anything but a refused read.
    """
    return {
        "plan": snapshot._section(run, org, _plan),
        "variables": snapshot._section(run, org, _variables),
        "secrets": snapshot._section(run, org, _secrets),
        "apps": snapshot._section(run, org, _apps),
    }


def committed(meta: Any, git: Run) -> dict[str, Any] | None:
    """
    Return ``snapshot/org.yml`` as the commit ``meta`` has checked out holds it.

    None when it holds none. Raises what ``snapshot.committed`` raises.
    """
    return snapshot.committed(meta, NAME, git)


def write(meta: Any, org: str, observed: dict[str, Any], taken: dict[str, Any]) -> Any:
    """Write ``observed`` as ``snapshot/org.yml``; return its path."""
    path = snapshot.path_of(meta, NAME)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        HEADER.format(org=org) + blockyaml.dump({"taken": taken, **observed})
    )
    return path


def read_text(text: str) -> dict[str, Any]:
    """Return a snapshot's text as its mapping; raises ValueError for no mapping."""
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        msg = "the org's snapshot holds no mapping"
        raise ValueError(msg)
    return data


def differences(
    before: dict[str, Any], after: dict[str, Any]
) -> list[snapshot.Difference]:
    """
    Return every value of ``SECTIONS`` that differs from ``before`` to ``after``.

    Within a readable mapping each key is its own difference;
    any other section that differs is one difference of the whole section.
    """
    found: list[snapshot.Difference] = []
    for section in SECTIONS:
        old, new = before.get(section), after.get(section)
        if old == new:
            continue
        keyed = all(
            isinstance(side, dict) and "unreadable" not in side for side in (old, new)
        )
        if keyed:
            assert isinstance(old, dict)  # noqa: S101 - narrowed above
            assert isinstance(new, dict)  # noqa: S101 - narrowed above
            found += [
                snapshot.Difference(section, key, old.get(key), new.get(key))
                for key in sorted(set(old) | set(new))
                if old.get(key) != new.get(key)
            ]
        else:
            found.append(snapshot.Difference(section, section, old, new))
    return found


def _plan(run: Run, org: str) -> Any:
    found = snapshot._get(run, f"orgs/{org}", pages=False)
    return (found.get("plan") or {}).get("name")


def _variables(run: Run, org: str) -> dict[str, Any]:
    pages = snapshot._get(run, f"orgs/{org}/actions/variables?per_page=100")
    return {item["name"]: item["value"] for page in pages for item in page["variables"]}


def _secrets(run: Run, org: str) -> dict[str, Any]:
    # A secret is its name and update time; the forge never answers its value.
    pages = snapshot._get(run, f"orgs/{org}/actions/secrets?per_page=100")
    return {
        item["name"]: {"updated_at": item["updated_at"]}
        for page in pages
        for item in page["secrets"]
    }


def _apps(run: Run, org: str) -> list[str]:
    pages = snapshot._get(run, f"orgs/{org}/installations?per_page=100")
    return sorted(
        str(item["app_slug"]) for page in pages for item in page["installations"]
    )
