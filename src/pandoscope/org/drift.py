"""
Live drift from the committed snapshot, as status and apply report it (#77).

Drift in what a run would write is DRIFT, and ``apply`` refuses on it (ruling 7);
drift in what config does not manage is a NOTE (second-round ruling 9).
"""

from __future__ import annotations

import json
from typing import Any

from pandoscope.org.checks import PLAN_REFUSAL
from pandoscope.org.member import Member
from pandoscope.org.orgconf import OrgConf, Rule, admits, rules_for
from pandoscope.org.ownreconcile import holds_roles
from pandoscope.org.records import UNKNOWN, VERIFIED, Record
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
# The rule kinds a run writes whatever their scope: it deletes them out of scope.
EVERYWHERE = ("var", "ruleset")


def managed(conf: OrgConf, member: Member, difference: Difference) -> bool:
    """
    Return whether a run of ``apply`` for ``member`` writes what ``difference`` names.

    It writes the repository's existence, the entry's settings,
    every setting and secret the confs scope over it,
    every variable and ruleset the confs declare, whatever their scope,
    and its collaborators where the collaborators sync holds roles
    (``ownreconcile.holds_roles``). Of a secret scoped over it, the snapshot
    tells only one live lacks: a changed update time, or one the snapshot lacked,
    is not managed (a replacement from a newer file is the secrets directory's).
    A whole section that changed, as from readable to unreadable, is managed
    when any of those rules of its kind exists.
    """
    section, key = difference.section, difference.key
    if section == "present":
        return True
    if section == "collaborators":
        return holds_roles(conf, member.repo)
    if section == "settings" and key in ENTRY_SETTINGS:
        return True
    kind = SECTION_KINDS.get(section)
    if kind is None:
        return False
    names = {rule.name for rule in written_rules(conf, member) if rule.kind == kind}
    if key == section:
        return bool(names)
    if section == "secrets":
        # DECISION:SEC — the credentials sync sets a secret live lacks and
        # replaces one that exists only from a file newer than live's copy
        # (orgsecrets.newer), which the secrets directory decides, not the
        # snapshot; so only a secret the snapshot holds and live lacks is
        # drift in what apply would write
        # (finding 1 of the fourth sonnet review of #86).
        missing = difference.before is not None and difference.after is None
        return key in names and missing
    return key in names


def written_rules(conf: OrgConf, member: Member) -> list[Rule]:
    """
    Return the rules a run of ``apply`` for ``member`` writes on it, in conf order.

    The settings and secrets the confs scope over it, and every variable and
    ruleset the confs declare: meta's credentials sync deletes a declared
    variable on a repository its scope excludes, and the rulesets sync
    a declared ruleset (finding 0 of the mythos review of #86).
    A secret outside its scope is deleted only with ``--force``,
    which apply never passes.
    """
    return [
        rule
        for rule in conf.rules
        if rule.kind in EVERYWHERE or admits(rule.scope, member.repo.name)
    ]


def drift_records(
    conf: OrgConf,
    member: Member,
    differences: list[Difference],
    *,
    strict: bool = False,
) -> list[Record]:
    """
    Return one record per difference of live from the committed snapshot.

    A difference in presence says how the repository was found;
    any other is DRIFT where ``managed``, else NOTE.
    ``strict`` makes every difference DRIFT: ``apply org`` refuses on drift
    anywhere in the org, whatever it would write (ruling 6 of #96).
    ``desired`` is the snapshot's value, as the last apply left it;
    ``observed`` is live's.
    """
    records = []
    for difference in differences:
        before, after = _shown(difference.before), _shown(difference.after)
        if difference.section == "present":
            records.append(_presence(member.full, after=bool(difference.after)))
            continue
        drifted = strict or managed(conf, member, difference)
        state = "DRIFT" if drifted else "NOTE"
        what = f"{member.full} {difference.section} {difference.key}"
        text = f"the snapshot has {before}, live has {after}"
        records.append(Record(what, state, text, desired=before, observed=after))
    return records


def unread_sections(live: dict[str, Any]) -> dict[str, str]:
    """
    Return each section of ``live`` the caller may not read, with the forge's reason.

    The plan's refusal of rulesets is no refused read:
    it is a limit of the plan that nobody can change (#77).
    """
    return {
        section: str(value["unreadable"])
        for section, value in live.items()
        if isinstance(value, dict)
        and "unreadable" in value
        and PLAN_REFUSAL not in str(value["unreadable"])
    }


def unread_records(member: Member, live: dict[str, Any]) -> list[Record]:
    """
    Return one UNREAD record per section of ``live`` the caller may not read.

    Ruling 1 of #75 (2026-11-30): nobody has to act on a refused read,
    its grade is unknown, and it leaves the report not verified.
    """
    return [
        Record(
            f"{member.full} {section}",
            "UNREAD",
            f"not read: {reason}",
            grade=UNKNOWN,
        )
        for section, reason in unread_sections(live).items()
    ]


def unread_written(conf: OrgConf, member: Member, live: dict[str, Any]) -> list[str]:
    """
    Return each section of ``live`` the caller may not read that a run writes.

    A section is written when ``managed`` counts a change of the whole section:
    a rule of its kind that the run writes exists, or, for collaborators,
    the collaborators sync holds roles there.
    """
    return [
        section
        for section in unread_sections(live)
        if managed(conf, member, Difference(section, section, None, None))
    ]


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
