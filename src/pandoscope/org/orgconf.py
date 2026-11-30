"""
An org's own settings files, as meta's reconcilers read them.

The four confs under ``scripts/`` in the org's meta checkout declare what each
repository of the org gets, each entry with a scope:
``all``, ``only:r1,r2`` or ``except:r1,r2``.
Grammar authority: meta's ``scripts/lib/scope.sh`` and each conf's header.
Mirrored pair: a grammar change in meta's confs changes this module in the same arc.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

SETTINGS_CONF = "repo-settings.conf"
RULESETS_CONF = "repo-rulesets.conf"
CREDENTIALS_CONF = "actions-credentials.conf"
COLLABORATORS_CONF = "repo-collaborators.conf"
CONFS = (SETTINGS_CONF, RULESETS_CONF, CREDENTIALS_CONF, COLLABORATORS_CONF)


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
    ``switch`` and ``managed_role`` the collaborators conf's facts.
    """

    org: str
    rules: list[Rule]
    apps: list[str]
    switch: str | None
    managed_role: str | None


def admits(scope: str, repo: str) -> bool:
    """
    Return whether ``scope`` admits ``repo``.

    Raises ValueError for a scope outside the grammar.
    """
    raise NotImplementedError


def read_org_conf(meta: Path) -> OrgConf:
    """
    Return what the confs under ``meta/scripts`` declare.

    Raises ValueError naming the file
    when a conf is missing, has no ``ORG=`` line or an entry with a scope
    outside the grammar, and when the confs name more than one org.
    """
    raise NotImplementedError


def rules_for(conf: OrgConf, repo: str) -> list[Rule]:
    """Return the rules of ``conf`` whose scope admits ``repo``, in conf order."""
    raise NotImplementedError
