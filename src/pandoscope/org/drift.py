"""
Live drift from the committed snapshot, as status and apply report it (#77).

Drift in what a run would write is DRIFT, and ``apply`` refuses on it (ruling 7);
drift in what config does not manage is a NOTE (second-round ruling 9).
"""

from __future__ import annotations

import json
from typing import Any

from pandoscope.org.member import Member
from pandoscope.org.orgconf import OrgConf, rules_for
from pandoscope.org.records import VERIFIED, Record
from pandoscope.org.snapshot import Difference

# The repository's own fields the entry and the per-repo steps write.
ENTRY_SETTINGS = ("visibility", "description", "default_branch")
# The rule kind each snapshot section is managed by.
SECTION_KINDS = {
    "settings": "setting",
    "variables": "var",
    "secrets": "secret",
    "rulesets": "ruleset",
}


def managed(conf: OrgConf, member: Member, difference: Difference) -> bool:
    """
    Return whether a run of ``apply`` for ``member`` writes what ``difference`` names.

    It writes the repository's existence, the entry's settings,
    every setting, variable, secret and ruleset the confs scope over it,
    and its collaborators. A whole section that changed, as from readable
    to unreadable, is managed when any rule of its kind is scoped over it.
    """
    section, key = difference.section, difference.key
    if section in ("present", "collaborators"):
        return True
    if section == "settings" and key in ENTRY_SETTINGS:
        return True
    kind = SECTION_KINDS.get(section)
    if kind is None:
        return False
    names = {
        rule.name for rule in rules_for(conf, member.repo.name) if rule.kind == kind
    }
    if key == section:
        return bool(names)
    return key in names


def drift_records(
    conf: OrgConf, member: Member, differences: list[Difference]
) -> list[Record]:
    """
    Return one record per difference of live from the committed snapshot.

    A difference in presence says how the repository was found;
    any other is DRIFT where ``managed``, else NOTE.
    ``desired`` is the snapshot's value, as the last apply left it;
    ``observed`` is live's.
    """
    records = []
    for difference in differences:
        before, after = _shown(difference.before), _shown(difference.after)
        if difference.section == "present":
            records.append(_presence(member.full, after=bool(difference.after)))
            continue
        state = "DRIFT" if managed(conf, member, difference) else "NOTE"
        what = f"{member.full} {difference.section} {difference.key}"
        text = f"the snapshot has {before}, live has {after}"
        records.append(Record(what, state, text, desired=before, observed=after))
    return records


def secret_notes(conf: OrgConf, member: Member, live: dict[str, Any]) -> list[Record]:
    """
    Return a NOTE per secret the confs scope over ``member``: what could be checked.

    A secret's value can never be read, so equal means it exists;
    the note names its update time (ruling 5 of #75).
    A secret live lacks is no note: the reconcile reports it.
    """
    secrets = live.get("secrets")
    if not isinstance(secrets, dict) or "unreadable" in secrets:
        return []
    names = [
        rule.name
        for rule in rules_for(conf, member.repo.name)
        if rule.kind == "secret" and rule.name in secrets
    ]
    return [
        Record(
            f"{member.full} secrets {name}",
            "NOTE",
            f"exists, updated {secrets[name]['updated_at']}; its value cannot be read,"
            " so it is checked for existence, not for the value",
            observed=str(secrets[name]["updated_at"]),
        )
        for name in names
    ]


def _presence(full: str, *, after: bool) -> Record:
    if after:
        text = "absent from the snapshot, present on live: created outside the tool"
        return Record(f"{full} exists", "DRIFT", text, "absent", "present", VERIFIED)
    text = (
        "present in the snapshot, not visible on live:"
        " deleted outside the tool, or no longer readable to this login"
    )
    return Record(f"{full} exists", "DRIFT", text, "present", "not visible", VERIFIED)


def _shown(value: Any) -> str:
    """A snapshot value as one short string: absent, a plain string, or JSON."""
    if value is None:
        return "absent"
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True)
