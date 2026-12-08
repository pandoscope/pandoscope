"""
The fake forge for the org commands: gh's accounts and the org's own state (#96).

It extends ``FakeForge`` with what ``init org`` and ``status org`` read above
the repositories: gh's accounts and their tokens, the org's variables,
secrets and installed apps. The caller ``principal`` owns org ``o``.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .forgefake import LOGIN, NOT_FOUND, FakeForge

ORG_SECTION = """\
org_settings:
  plan: free
  protection: merge-bot
  board:
    title: o
  release_bot:
    name: o-release-bot
  variables:
    - name: LABELS_SYNC_ENABLED
      value: "true"
      scope: all
    - name: BOT_MERGE_ENABLED
      value: "true"
      scope: only:meta,lean
  secrets:
    - name: LABELS_TOKEN
      scope: all
      purpose: a token with the repo scope, for the labels sync workflow
"""


class OrgForge(FakeForge):
    """``FakeForge`` with gh's accounts and the org-level state of org ``o``."""

    def __init__(self) -> None:
        super().__init__()
        self.members[LOGIN] = "admin"
        self.scopes = ["repo", "admin:org", "workflow"]
        # gh's accounts: login, and whether it is the active one.
        self.accounts: list[tuple[str, bool]] = [(LOGIN, True)]
        self.org_variables: dict[str, str] = {}
        self.org_secrets: dict[str, str] = {}
        self.apps: list[str] = []
        # The org-level sections whose read the forge refuses.
        self.refused_org: set[str] = set()

    def __call__(self, cmd: Sequence[str], cwd: Path | None = None) -> str:
        cmd = tuple(cmd)
        if cmd[:3] == ("gh", "auth", "status"):
            self.calls.append(cmd)
            items = [{"login": a, "active": active} for a, active in self.accounts]
            return json.dumps({"hosts": {"github.com": items}})
        if cmd[:3] == ("gh", "auth", "token"):
            self.calls.append(cmd)
            return f"token-of-{cmd[-1]}\n"
        if cmd[:2] == ("gh", "api"):
            args = [arg for arg in cmd[2:] if arg not in ("--paginate", "--slurp")]
            path = args[0].split("?")[0]
            section = path.removeprefix(f"orgs/{self.owner}/")
            if section in ("actions/variables", "actions/secrets", "installations"):
                self.calls.append(cmd)
                return self._org_level(section)
        return super().__call__(cmd, cwd)

    def _org_level(self, section: str) -> str:
        if self.offline:
            raise RuntimeError(f"command failed (exit 1): gh\nstderr: {LOGIN} offline")
        if section in self.refused_org:
            msg = f"command failed (exit 1): gh api orgs/o/{section}\n{NOT_FOUND}"
            raise RuntimeError(msg)
        found: list[Any]
        if section == "actions/variables":
            items = [{"name": k, "value": v} for k, v in self.org_variables.items()]
            found = [{"total_count": len(items), "variables": items}]
        elif section == "actions/secrets":
            items = [{"name": k, "updated_at": v} for k, v in self.org_secrets.items()]
            found = [{"total_count": len(items), "secrets": items}]
        else:
            items = [{"app_slug": slug} for slug in self.apps]
            found = [{"total_count": len(items), "installations": items}]
        return json.dumps(found)
