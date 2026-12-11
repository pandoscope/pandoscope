"""
Whether a staged selection hangs together (#138).

What ``apply org --patch`` and ``--staged`` check before any write:

- a created repository needs its stamp;
- a repository's settings, and anything else of it, need the repository;
- a created repository is reconciled whole, so its creation needs all of it;
- an org-level variable or secret scoped to repositories needs those
  repositories, where this run creates them: the public ones an ``except:``
  scope admits, as its org-level copy reaches no private one
  (``orgwrites.selection``).
"""

from __future__ import annotations

from pandoscope.org.orgproject import ORG, STAMPED, TAKEN, Change
from pandoscope.org.orgstatus import OrgConfig
from pandoscope.org.orgwrites import selection


def incoherent(
    config: OrgConfig, changes: list[Change], chosen: list[Change]
) -> list[str]:
    """Return what does not hang together in ``chosen`` of ``changes``, a line each."""
    org = config.org
    creations = {c.name: c for c in changes if c.section == "present" and c.created}
    found: list[str] = []
    for name, creation in creations.items():
        mine = [c for c in changes if c.name == name and c.created and c != creation]
        found += _created(f"{org}/{name}", creation, mine, chosen)
    scopes = {
        **{("variables", item.name): item.scope for item in config.section.variables},
        **{("secrets", item.name): item.scope for item in config.section.all_secrets()},
    }
    for change in chosen:
        scope = scopes.get((change.section, change.key), "all")
        if change.name != ORG or scope == "all":
            continue
        for name in selection(scope, config.plan):
            needed = creations.get(name)
            if needed is None or needed in chosen:
                continue
            found.append(
                f"{org} {change.section} {change.key}: scoped {scope}, it needs"
                f" {org}/{name}, whose creation is not staged"
            )
    return found


def _created(
    full: str, creation: Change, mine: list[Change], chosen: list[Change]
) -> list[str]:
    """What does not hang together of one repository the plan creates."""
    if creation not in chosen:
        return [
            f"{full}: {c.section} {c.key} needs the repository:"
            " stage its present: true too"
            for c in mine
            if c in chosen
        ]
    found = []
    if any(c.section == TAKEN and c not in chosen for c in mine):
        found.append(
            f"{full}: a created repository needs its stamp: stage the line"
            f" '- {STAMPED}' of its taken.steps too"
        )
    rest = [c for c in mine if c.section != TAKEN and c not in chosen]
    if rest:
        named = ", ".join(f"{c.section} {c.key}" for c in rest)
        found.append(
            f"{full}: a created repository is reconciled whole: stage {named} too,"
            " or leave out its creation"
        )
    return found
