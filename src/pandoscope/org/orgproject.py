"""
The projection: what each snapshot holds after ``apply org``, from its plan (#138).

Each change the plan makes that a snapshot shows is a ``Change``: the snapshot
(``org`` or a repository's name), its section and key, and the value the
snapshot holds after the run. ``apply org --patch`` writes the projected
snapshots into the config checkout, and the owner stages the changes to apply
(``orgstaged`` reads them back).

The plan's records name the changes: an org-level CHANGE of the board, the
release bot, a variable or a secret; a repository the run creates and its stamp;
and each line of a reconcile that would fix something, as the reconcilers word
it (``fix_key``). Of a repository the run creates, the reconcile's plan names
what it will set (``ownreconcile.needs``), and that is its projection, with the
secrets it will set: the plan names their files once, for the org, so they come
from the confs and the files under ``.secrets``.

A secret the run sets reads ``updated_at: set by this run`` (``PENDING``): its
update time is the forge's, unknown before the run. The reader takes that value
as the change planned (``orgstaged``).
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any

from pandoscope.org import orgsnapshot, snapshot
from pandoscope.org.member import SECRETS_DIR
from pandoscope.org.orgconf import OrgConf, rules_for
from pandoscope.org.orgrun import RepoPlan
from pandoscope.org.orgsecrets import file_state
from pandoscope.org.orgstatus import OrgConfig
from pandoscope.org.records import Record
from pandoscope.org.rulesetbodies import BODIES

ORG = orgsnapshot.NAME
# What a secret's update time is in a projection: the forge sets it.
PENDING = "set by this run"
# The stamp's line in a snapshot's ``taken.steps``, and its section and key.
# DECISION:SCOPE — no section of a snapshot shows a stamp, so the projection
# carries it as the step line the snapshot after the run records; the reader
# takes it as chosen where the index adds that line.
STAMPED = "first commit stamped"
TAKEN = "taken"
# A planned step's state, and the state its snapshot records once it ran.
DONE_STATES = {"would create": "created", "would stamp": "stamped"}
# The reconcilers by name, as a reconcile's lines name them.
RECONCILERS = ("settings", "rulesets", "credentials", "collaborators")
# A planned reconcile line: the reconciler, then the fix as it would be applied.
WOULD_FIX = re.compile(r"^(?P<reconciler>\w+): DRIFT\s+(?P<fix>.*) \(would fix\)$")
# What the reconcile of a repository that does not exist yet will set.
WILL_SET = (
    (re.compile(r"^will set setting (?P<key>\w+) = (?P<value>\S+) "), "settings"),
    (re.compile(r"^will set variable (?P<key>\S+) = (?P<value>\S+) "), "variables"),
    (re.compile(r"^will place protection rule (?P<key>\S+) "), "rulesets"),
    (re.compile(r"^will grant (?P<key>\S+) write,"), "collaborators"),
)


@dataclass(frozen=True)
class Change:
    """
    One change of a snapshot the plan makes.

    ``name`` is the snapshot: ``org`` or a repository's name.
    ``section`` and ``key`` say where in it; ``value`` is what it holds after the
    run, None where the key goes. ``sources`` are the plan's records it comes
    from, as ``(what, text)``. ``created`` marks a change of a repository the
    run creates.
    """

    name: str
    section: str
    key: str
    value: Any
    sources: tuple[tuple[str, str], ...]
    created: bool = False


def planned_changes(
    config: OrgConfig, org_recs: list[Record], repos: list[RepoPlan], conf: OrgConf
) -> list[Change]:
    """Return each change of a snapshot the plan of ``org_recs`` and ``repos`` makes."""
    found = _org_changes(config, org_recs)
    for item in repos:
        found += _repo_changes(item, conf)
    return found


def _org_changes(config: OrgConfig, org_recs: list[Record]) -> list[Change]:
    """The org-level changes: the release bot, the board, variables and secrets."""
    org, section = config.org, config.section
    found = []
    for record in org_recs:
        if record.state != "CHANGE":
            continue
        source = ((record.what, record.text),)
        words = record.what.removeprefix(f"{org} ")
        if words == "release bot":
            slug = section.release_bot.name.lower()
            found.append(Change(ORG, "apps", slug, True, source))
        elif words == "board" and record.observed == "absent":
            url = (
                section.board.url or f"the board {section.board.title!r} apply creates"
            )
            found.append(Change(ORG, "variables", "PROJECT_BOARD_URL", url, source))
        elif words.startswith("variables "):
            key = words.split()[1]
            found.append(Change(ORG, "variables", key, record.desired, source))
        elif words.startswith("secrets "):
            key = words.split()[1]
            found.append(Change(ORG, "secrets", key, {"updated_at": PENDING}, source))
    return found


def _repo_changes(item: RepoPlan, conf: OrgConf) -> list[Change]:
    """One repository's changes: its creation, its stamp, each fix of its reconcile."""
    name, full = item.member.repo.name, item.member.full
    created = any(
        r.step == "exists" and r.state == "would create" for r in item.planned
    )
    if created:
        # DECISION:SCOPE — a repository the run creates is reconciled whole:
        # its reconcile cannot be planned key by key before it exists, so every
        # record of it stands in the plan with its creation, and the check of
        # the selection refuses a part of it (``orgcoherent``).
        every = tuple((record.what, record.text) for record in item.records)
        found = [Change(name, "present", "present", True, every, created=True)]
    else:
        found = []
    for report in item.planned:
        if report.step == "first commit" and report.state == "would stamp":
            source = tuple(
                (r.what, r.text)
                for r in item.records
                if r.what == f"{full} first commit"
            )
            stamp = Change(name, TAKEN, STAMPED, STAMPED, source, created=created)
            found.append(stamp)
        if report.step != "reconcile":
            continue
        if created:
            found += _will_set_secrets(item, found[0].sources, conf)
        for line in report.lines:
            if created:
                found += _will_set(name, line, found[0].sources)
                continue
            fix = WOULD_FIX.match(line)
            if fix is None:
                continue
            key = fix_key(name, fix["reconciler"], fix["fix"], conf)
            if key is not None:
                source = ((f"{full} reconcile", line),)
                found.append(Change(name, *key, source))
    return found


def _will_set(
    name: str, line: str, sources: tuple[tuple[str, str], ...]
) -> list[Change]:
    """The change a line of a repository's reconcile names before it exists."""
    for pattern, section in WILL_SET:
        found = pattern.match(line)
        if found is None:
            continue
        key = found["key"]
        value: Any = "write"
        if section == "settings":
            value = _setting(found["value"])
        elif section == "variables":
            value = found["value"]
        elif section == "rulesets":
            value = _ruleset(key)
        return [Change(name, section, key, value, sources, created=True)]
    return []


def _will_set_secrets(
    item: RepoPlan, sources: tuple[tuple[str, str], ...], conf: OrgConf
) -> list[Change]:
    """
    The secrets the reconcile of a repository the run creates sets on it.

    The credentials sync sets a repository's own copy of a secret from its file,
    where the file is filled (``synccreds.Creds.secret_file``) and the repository
    is private or an ``only:`` scope names it (``needs_copy``): an org-level copy
    reaches the rest.
    """
    repo, secrets = item.member.repo, item.member.meta / SECRETS_DIR
    return [
        Change(repo.name, "secrets", rule.name, {"updated_at": PENDING}, sources, True)
        for rule in rules_for(conf, repo.name)
        if rule.kind == "secret"
        and (repo.private or rule.scope.startswith("only:"))
        and file_state(secrets / rule.value) == "filled"
    ]


def fix_key(
    name: str, reconciler: str, fix: str, conf: OrgConf
) -> tuple[str, str, Any] | None:
    """
    Return the section, key and value a reconciler's fix on ``name`` writes.

    ``fix`` is the fix as ``syncreport.Report.apply`` words it; None for a fix
    no snapshot of ``name`` shows (a managed app's coverage of the repository).
    """
    if reconciler == "settings":
        found = re.match(rf"^{re.escape(name)} (\w+): .*, declared (\S+)$", fix)
        return None if found is None else ("settings", found[1], _setting(found[2]))
    if reconciler == "rulesets":
        found = re.match(rf"^{re.escape(name)} ruleset '([^']+)': (.*)$", fix)
        if found is None:
            return None
        gone = found[2].startswith("outside the ruleset's scope")
        return "rulesets", found[1], None if gone else _ruleset(found[1])
    if reconciler == "credentials":
        return _credential(name, fix, conf)
    if reconciler == "collaborators":
        found = re.match(rf"^{re.escape(name)} (\S+): \S+, declared (\w+)", fix)
        return None if found is None else ("collaborators", found[1], found[2])
    return None


def _credential(name: str, fix: str, conf: OrgConf) -> tuple[str, str, Any] | None:
    """A variable's or secret's fix: set, replaced, or a copy deleted."""
    found = re.match(rf"^{re.escape(name)} (var|secret) (\S+): (.*)$", fix)
    if found is None:
        return None
    kind, key, rest = found[1], found[2], found[3]
    if kind == "secret":
        return "secrets", key, {"updated_at": PENDING}
    wants = re.search(r"config wants '(.*)'$", rest)
    if wants:
        return "variables", key, wants[1]
    if rest == "missing":
        declared = [r.value for r in conf.rules if r.kind == "var" and r.name == key]
        return "variables", key, declared[0] if declared else None
    return "variables", key, None


def _setting(value: str) -> Any:
    """A declared setting's value as the forge's JSON, and so the snapshot, holds it."""
    if value in ("true", "false"):
        return value == "true"
    return value


def _ruleset(name: str) -> dict[str, Any]:
    """The canonical body of ruleset ``name``, as a snapshot holds a ruleset."""
    body = BODIES.get(name, {})
    return {key: body.get(key) for key in snapshot.RULESET_FIELDS}


def project(base: dict[str, Any] | None, changes: list[Change]) -> dict[str, Any]:
    """
    Return the sections of the snapshot ``base`` with ``changes`` made.

    ``base`` is the committed snapshot (None: a repository it does not hold);
    its ``taken`` is left out, as the writer names the run that takes it.
    """
    out = copy.deepcopy({k: v for k, v in (base or {}).items() if k != TAKEN})
    if base is None:
        out["present"] = False
    for change in changes:
        if change.section == TAKEN:
            continue
        if change.section == "present":
            out["present"] = True
            continue
        if change.section == "apps":
            out["apps"] = sorted({*(out.get("apps") or []), change.key})
            continue
        held = out.get(change.section)
        if not isinstance(held, dict) or "unreadable" in held:
            held = {}
        if change.value is None:
            held.pop(change.key, None)
        else:
            held[change.key] = change.value
        out[change.section] = held
    return out


def planned_steps(item: RepoPlan) -> list[str]:
    """The steps of ``item`` as its snapshot names them once they ran."""
    return [
        f"{report.step} {DONE_STATES.get(report.state, report.state)}"
        for report in item.planned
    ]
