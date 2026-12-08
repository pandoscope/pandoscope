"""
An org's own settings files, as meta's reconcilers read them.

The four confs under ``scripts/`` in the org's meta checkout declare what each
repository of the org gets, each entry with a scope:
``all``, ``only:r1,r2`` or ``except:r1,r2``.
Grammar authority: meta's ``scripts/lib/scope.sh`` and each conf's header.
Mirrored pair: a grammar change in meta's confs changes this module in the same arc.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

SETTINGS_CONF = "repo-settings.conf"
RULESETS_CONF = "repo-rulesets.conf"
CREDENTIALS_CONF = "actions-credentials.conf"
COLLABORATORS_CONF = "repo-collaborators.conf"
CONFS = (SETTINGS_CONF, RULESETS_CONF, CREDENTIALS_CONF, COLLABORATORS_CONF)
ORG_LINE = re.compile(r'^ORG="([^"]*)"$', re.MULTILINE)
QUOTED = re.compile(r'^\s*"([^"]*)"\s*$', re.MULTILINE)
SCALAR = r'^{}="([^"]*)"$'


@dataclass(frozen=True)
class Rule:
    """
    One scoped entry of a conf.

    ``conf`` is the conf's file name and ``entry`` the entry as written.
    ``kind`` is ``setting``, ``ruleset``, ``var`` or ``secret``;
    ``name`` the setting key, the ruleset's name, or the variable's or secret's name;
    ``value`` the setting's or variable's value, the ruleset's file,
    or the file a secret is read from.
    """

    conf: str
    entry: str
    kind: str
    name: str
    value: str
    scope: str


@dataclass(frozen=True)
class OrgConf:
    """
    What an org's confs declare.

    ``org`` is the org every conf names; ``rules`` the scoped entries;
    ``apps`` the apps the credentials conf manages;
    ``switch`` and ``managed_role`` the collaborators conf's facts;
    ``agent`` the org's agent, which pandoscope's own collaborators reconciler
    grants write on every repository (None: no such grant, as in meta's confs).
    """

    org: str
    rules: list[Rule]
    apps: list[str]
    switch: str | None
    managed_role: str | None
    agent: str | None = None


def admits(scope: str, repo: str) -> bool:
    """
    Return whether ``scope`` admits ``repo``.

    Raises ValueError for a scope outside the grammar.
    """
    kind, _, listed = scope.partition(":")
    if scope == "all":
        return True
    if kind not in ("only", "except") or not listed:
        msg = (
            f"scope={scope!r} is outside the grammar all, only:<repos>, except:<repos>"
        )
        raise ValueError(msg)
    repos = listed.split(",")
    if kind == "only":
        return repo in repos
    return repo not in repos


def read_org_conf(meta: Path) -> OrgConf:
    """
    Return what the confs under ``meta/scripts`` declare.

    Raises ValueError naming the file
    when a conf is missing, has no ``ORG=`` line or an entry with a scope
    outside the grammar, and when the confs name more than one org.
    """
    scripts = meta / "scripts"
    texts: dict[str, str] = {}
    for name in CONFS:
        path = scripts / name
        if not path.exists():
            msg = f"{path} is missing; the org's own settings files are {CONFS}"
            raise ValueError(msg)
        texts[name] = path.read_text()
    orgs: dict[str, str] = {}
    for name, text in texts.items():
        found = ORG_LINE.search(text)
        if not found:
            msg = f"{scripts / name} has no ORG= line"
            raise ValueError(msg)
        orgs[name] = found.group(1)
    if len(set(orgs.values())) > 1:
        msg = f"the confs under {scripts} name more than one org: {orgs}"
        raise ValueError(msg)
    rules = [
        *_rules(texts, SETTINGS_CONF, "SETTINGS", _setting),
        *_rules(texts, RULESETS_CONF, "RULESETS", _ruleset),
        *_rules(texts, CREDENTIALS_CONF, "CREDENTIALS", _credential),
    ]
    for rule in rules:
        try:
            admits(rule.scope, "")
        except ValueError as error:
            msg = f"{scripts / rule.conf}: entry {rule.entry!r}: {error}"
            raise ValueError(msg) from error
    collaborators = texts[COLLABORATORS_CONF]
    return OrgConf(
        org=orgs[SETTINGS_CONF],
        rules=rules,
        apps=_array(texts[CREDENTIALS_CONF], "MANAGED_APPS"),
        switch=_scalar(collaborators, "SWITCH"),
        managed_role=_scalar(collaborators, "MANAGED_ROLE"),
    )


def rules_for(conf: OrgConf, repo: str) -> list[Rule]:
    """Return the rules of ``conf`` whose scope admits ``repo``, in conf order."""
    return [rule for rule in conf.rules if admits(rule.scope, repo)]


def _array(text: str, name: str) -> list[str]:
    """Return the quoted entries of the bash array ``name`` in ``text``; [] without."""
    found = re.search(rf"^{name}=\(\n(.*?)^\)", text, re.MULTILINE | re.DOTALL)
    if not found:
        return []
    return QUOTED.findall(found.group(1))


def _scalar(text: str, name: str) -> str | None:
    found = re.search(SCALAR.format(name), text, re.MULTILINE)
    return found.group(1) if found else None


def _rules(
    texts: dict[str, str],
    conf: str,
    array: str,
    parse: Callable[[str, str], Rule],
) -> list[Rule]:
    return [parse(conf, entry) for entry in _array(texts[conf], array)]


def _fields(conf: str, entry: str, count: int) -> list[str]:
    fields = entry.split("|")
    if len(fields) != count:
        msg = f"{conf}: entry {entry!r} has {len(fields)} fields, expected {count}"
        raise ValueError(msg)
    return fields


def _setting(conf: str, entry: str) -> Rule:
    key, value, scope = _fields(conf, entry, 3)
    return Rule(conf, entry, "setting", key, value, scope)


def _ruleset(conf: str, entry: str) -> Rule:
    file, scope = _fields(conf, entry, 2)
    return Rule(conf, entry, "ruleset", file.removesuffix(".json"), file, scope)


def _credential(conf: str, entry: str) -> Rule:
    kind, name, scope, value = _fields(conf, entry, 4)
    if kind not in ("var", "secret"):
        msg = f"{conf}: entry {entry!r} is a {kind!r}, expected var or secret"
        raise ValueError(msg)
    return Rule(conf, entry, kind, name, value, scope)
