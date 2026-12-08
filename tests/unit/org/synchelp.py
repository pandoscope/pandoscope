"""
What the reconcilers' tests build on: the org ``o`` on the fake forge, and rules.

By default the org holds ``webapp``, public, and ``vault``, private, and its
org file declares ``vault`` private; gh's token names no scopes (an app token),
so the private check judges the listing against the org file alone.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from pandoscope.org.orgconf import OrgConf, Rule
from pandoscope.org.rulesetbodies import BODIES
from pandoscope.org.synccollab import sync_collaborators
from pandoscope.org.synccredentials import sync_credentials
from pandoscope.org.syncreport import Result
from pandoscope.org.syncrulesets import sync_rulesets
from pandoscope.org.syncscope import Context
from pandoscope.org.syncsettings import sync_settings

from .forgefake import LiveRepo
from .orgfake import OrgForge
from .syncfake import logged

ORG = "o"
Sync = Callable[[OrgConf, Context, bool], Result]
# The forge's update time of the converged org's secrets; a file changed
# before it, at it, and after it.
UPDATED = "2026-12-01T00:00:00Z"
BEFORE = datetime(2026, 11, 30, tzinfo=UTC)
AT = datetime(2026, 12, 1, tzinfo=UTC)
AFTER = datetime(2026, 12, 2, tzinfo=UTC)


def forge_of(*repos: tuple[str, bool, int]) -> OrgForge:
    """The org on the fake forge with ``repos``: name, private, id."""
    forge = OrgForge()
    forge.scopes = None
    forge.members = {"owner-human": "admin"}
    for name, private, number in repos or (
        ("webapp", False, 101),
        ("vault", True, 102),
    ):
        forge.repos[name] = LiveRepo(name, private, "", id=number)
    return forge


def material(path: Path, changed: datetime, text: str = "key material\n") -> Path:
    """Write a secret's material into ``path``, its modification time ``changed``."""
    path.write_text(text)
    stamp = changed.timestamp()
    os.utime(path, (stamp, stamp))
    return path


def context(
    forge: OrgForge,
    *,
    private: tuple[str, ...] = ("vault",),
    narrowed: str = "all",
    secrets: Path | None = None,
) -> Context:
    """A run's context on ``forge``."""
    return Context(forge, private, narrowed, secrets)


def setting(key: str, value: str, scope: str = "all") -> Rule:
    """A declared setting."""
    return Rule("test", f"{key}|{value}|{scope}", "setting", key, value, scope)


def ruleset(name: str, scope: str = "all") -> Rule:
    """A declared ruleset, its body by its name."""
    return Rule("test", f"{name}|{scope}", "ruleset", name, name, scope)


def var(name: str, value: str, scope: str = "all") -> Rule:
    """A declared variable."""
    return Rule("test", f"var|{name}|{scope}|{value}", "var", name, value, scope)


def secret(name: str, file: str, scope: str = "all") -> Rule:
    """A declared secret, its material in ``file`` of the secrets directory."""
    return Rule("test", f"secret|{name}|{scope}|{file}", "secret", name, file, scope)


def conf(
    *rules: Rule, apps: tuple[str, ...] = (), switch: str | None = None
) -> OrgConf:
    """What org ``o`` declares; collaborators are held at triage."""
    return OrgConf(ORG, list(rules), list(apps), switch, "triage")


def text(result: Result) -> str:
    """The run's lines as one text."""
    return "\n".join(result.lines)


def log(forge: OrgForge) -> str:
    """The forge's writes as one text, as the gh stub journalled them."""
    return "\n".join(logged(forge))


def settings(conf: OrgConf, ctx: Context, dry_run: bool) -> Result:
    """The settings reconciler."""
    return sync_settings(conf, ctx, dry_run=dry_run)


def rulesets(conf: OrgConf, ctx: Context, dry_run: bool) -> Result:
    """The rulesets reconciler, with pandoscope's bodies."""
    return sync_rulesets(conf, ctx, BODIES, dry_run=dry_run)


def credentials(conf: OrgConf, ctx: Context, dry_run: bool) -> Result:
    """The credentials reconciler."""
    return sync_credentials(conf, ctx, dry_run=dry_run)


def collaborators(conf: OrgConf, ctx: Context, dry_run: bool) -> Result:
    """The collaborators reconciler."""
    return sync_collaborators(conf, ctx, dry_run=dry_run)


SYNCS: dict[str, Sync] = {
    "settings": settings,
    "rulesets": rulesets,
    "credentials": credentials,
    "collaborators": collaborators,
}


def credentials_org(secrets: Path) -> tuple[OrgForge, OrgConf]:
    """
    A converged org for the credentials reconciler, and what it declares.

    The app ``the-bot`` is installed on all repositories; the variables ``BOT_ID``
    and ``STORE`` and the secret ``BOT_KEY`` live at org level and, as copies, on
    the private ``vault``, updated at ``UPDATED``; ``BOT_KEY``'s material is in
    ``secrets``, its file changed ``BEFORE`` that.
    """
    forge = forge_of()
    forge.apps = ["the-bot"]
    forge.org_variables = {"BOT_ID": "id-123", "STORE": "o/store"}
    forge.org_secrets = {"BOT_KEY": UPDATED}
    vault = forge.repos["vault"]
    vault.variables = {"BOT_ID": "id-123", "STORE": "o/store"}
    vault.secrets = {"BOT_KEY": UPDATED}
    secrets.mkdir(parents=True, exist_ok=True)
    material(secrets / "BOT_KEY.pem", BEFORE)
    declared = conf(
        var("BOT_ID", "id-123"),
        var("STORE", "o/store"),
        secret("BOT_KEY", "BOT_KEY.pem"),
        apps=("the-bot",),
    )
    return forge, declared
