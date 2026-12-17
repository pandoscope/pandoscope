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

from . import syncfake
from .forgefake import LOGIN, NOT_FOUND, FakeForge

ORG_SECTION = """\
org_settings:
  plan: free
  protection: merge-bot
  board:
    title: o
  release_bot:
    name: o-release-bot
    permissions:
      contents: write
      issues: write
      metadata: read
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
        self.scopes = ["repo", "admin:org", "workflow", "project"]
        # gh's accounts: login, and whether it is the active one.
        self.accounts: list[tuple[str, bool]] = [(LOGIN, True)]
        self.org_variables: dict[str, str] = {}
        self.org_secrets: dict[str, str] = {}
        self.apps: list[str] = []
        # The permissions each app holds, by slug, as ``GET /apps/<slug>`` answers;
        # an app not named here is answered with 404.
        self.app_permissions: dict[str, dict[str, str]] = {}
        # What ``GET /apps/<slug>`` prints for an app named here, in place of
        # its permissions: an answer that cannot be read as them.
        self.app_answers: dict[str, str] = {}
        # The permissions each installation of ``apps`` holds, by slug, as the
        # org's installations list them; an app not named here holds those of
        # ``app_permissions``: the owner has accepted all the app requests.
        self.installation_permissions: dict[str, dict[str, str]] = {}
        # The org-level sections whose read the forge refuses.
        self.refused_org: set[str] = set()
        # The org's projects, by URL; and the variables whose writes it drops.
        self.projects: list[str] = []
        self.dropped: set[str] = set()
        # Visibility of org variables and secrets ("all" unless named here),
        # and the repositories a "selected" one is selected for.
        self.org_variable_vis: dict[str, str] = {}
        self.org_variable_repos: dict[str, list[str]] = {}
        self.org_secret_vis: dict[str, str] = {}
        self.org_secret_repos: dict[str, list[str]] = {}
        # An installed app's installation, where it covers selected repositories
        # only: its id and the repositories it covers, None for a list the
        # forge refuses (``user/installations/<id>/repositories``).
        self.selected_installs: dict[str, tuple[int, list[str] | None]] = {}

    def __call__(self, cmd: Sequence[str], cwd: Path | None = None) -> str:
        cmd = tuple(cmd)
        if cmd[:2] == ("gh", "api") and "-X" not in cmd and not self.offline:
            syncfake.check_refused(self, cmd)
        repo_level = "--repo" in cmd
        if cmd[:3] == ("gh", "api", "-X") and cmd[4].startswith("user/installations/"):
            return self._install(cmd)
        if cmd[:3] == ("gh", "auth", "status"):
            self.calls.append(cmd)
            items = [{"login": a, "active": active} for a, active in self.accounts]
            return json.dumps({"hosts": {"github.com": items}})
        if cmd[:3] == ("gh", "auth", "token"):
            self.calls.append(cmd)
            return f"token-of-{cmd[-1]}\n"
        org_write = cmd[:3] in (("gh", "variable", "set"), ("gh", "project", "create"))
        if org_write and not repo_level:
            return self._org_write(cmd)
        if cmd[:3] == ("gh", "project", "list"):
            self.calls.append(cmd)
            return "".join(f"{url}\to\n" for url in self.projects)
        if cmd[:2] == ("bash", "-c") and "gh secret set" in cmd[2] and not repo_level:
            self.calls.append((*cmd, "-X"))
            self.org_secrets[cmd[4]] = self.stamp()
            self._visibility(cmd, self.org_secret_vis, self.org_secret_repos)
            return ""
        if cmd[:2] == ("gh", "api"):
            args = [arg for arg in cmd[2:] if arg not in ("--paginate", "--slurp")]
            path = args[0].split("?")[0]
            if path.startswith("apps/"):
                self.calls.append(cmd)
                return self._app(path)
            section = path.removeprefix(f"orgs/{self.owner}/")
            if section == "actions/variables" and "--jq" in args:
                self.calls.append(cmd)
                held = self.org_variables.get("PROJECT_BOARD_URL")
                return f"{held}\n" if held else ""
            if section == "actions/variables/PROJECT_BOARD_URL":
                self.calls.append(cmd)
                if "PROJECT_BOARD_URL" not in self.org_variables:
                    msg = f"command failed (exit 1): gh api {path}\n{NOT_FOUND}"
                    raise RuntimeError(msg)
                return self.org_variables["PROJECT_BOARD_URL"] + "\n"
            if section in ("actions/variables", "actions/secrets", "installations"):
                self.calls.append(cmd)
                return self._org_level(section)
            if section.endswith("/repositories") and section.startswith("actions/"):
                self.calls.append(cmd)
                return self._selected(section.split("/"))
            if path.startswith("user/installations/"):
                self.calls.append(cmd)
                return self._covered(int(path.split("/")[2]))
        return super().__call__(cmd, cwd)

    def _app(self, path: str) -> str:
        """A GitHub App as ``GET /apps/<slug>`` answers: its slug and permissions."""
        slug = path.removeprefix("apps/")
        if slug in self.app_answers:
            return self.app_answers[slug]
        if slug not in self.app_permissions:
            raise RuntimeError(f"command failed (exit 1): gh api {path}\n{NOT_FOUND}")
        held = self.app_permissions[slug]
        return json.dumps({"slug": slug, "permissions": held})

    def _org_write(self, cmd: tuple[str, ...]) -> str:
        """A variable set on the org, or a new project; marked as writes."""
        self.calls.append((*cmd, "-X"))
        if cmd[:3] == ("gh", "project", "create"):
            number = len(self.projects) + 1
            url = f"https://github.com/orgs/{self.owner}/projects/{number}"
            self.projects.append(url)
            return f"{url}\n"
        name, value = cmd[3], cmd[cmd.index("--body") + 1]
        if name not in self.dropped:
            self.org_variables[name] = value
            self._visibility(cmd, self.org_variable_vis, self.org_variable_repos)
        return ""

    @staticmethod
    def _visibility(
        cmd: tuple[str, ...], vis: dict[str, str], repos: dict[str, list[str]]
    ) -> None:
        """Keep the visibility a write of an org variable or secret names."""
        name = cmd[4] if cmd[0] == "bash" else cmd[3]
        if "--visibility" in cmd:
            vis[name] = cmd[cmd.index("--visibility") + 1]
        if "--repos" in cmd:
            repos[name] = [r for r in cmd[cmd.index("--repos") + 1].split(",") if r]

    def _selected(self, parts: list[str]) -> str:
        """The repositories an org variable or secret is selected for."""
        held = (
            self.org_variable_repos
            if parts[1] == "variables"
            else self.org_secret_repos
        )
        items = [{"name": name} for name in held.get(parts[2], [])]
        return json.dumps([{"total_count": len(items), "repositories": items}])

    def _covered(self, number: int) -> str:
        """The repositories an installation covers; refused without a reason."""
        for found, names in self.selected_installs.values():
            if found == number and names is not None:
                items = [{"name": name} for name in names]
                return json.dumps([{"total_count": len(items), "repositories": items}])
        msg = f"command failed (exit 1): gh api user/installations/{number}\nstderr: "
        raise RuntimeError(msg)

    def _install(self, cmd: tuple[str, ...]) -> str:
        """Add a repository, by its id, to an installation's coverage."""
        self.calls.append(cmd)
        parts = cmd[4].split("/")
        name = next(r.name for r in self.repos.values() if r.id == int(parts[4]))
        for app, (number, names) in self.selected_installs.items():
            if number == int(parts[2]):
                self.selected_installs[app] = (number, [*(names or []), name])
        return ""

    def _org_level(self, section: str) -> str:
        if self.offline:
            raise RuntimeError(f"command failed (exit 1): gh\nstderr: {LOGIN} offline")
        if section in self.refused_org:
            msg = f"command failed (exit 1): gh api orgs/o/{section}\n{NOT_FOUND}"
            raise RuntimeError(msg)
        found: list[Any]
        if section == "actions/variables":
            items = [
                {
                    "name": k,
                    "value": v,
                    "visibility": self.org_variable_vis.get(k, "all"),
                }
                for k, v in self.org_variables.items()
            ]
            found = [{"total_count": len(items), "variables": items}]
        elif section == "actions/secrets":
            items = [
                {
                    "name": k,
                    "updated_at": v,
                    "visibility": self.org_secret_vis.get(k, "all"),
                }
                for k, v in self.org_secrets.items()
            ]
            found = [{"total_count": len(items), "secrets": items}]
        else:
            items = [self._installation(slug) for slug in self.apps]
            found = [{"total_count": len(items), "installations": items}]
        return json.dumps(found)

    def _installation(self, slug: str) -> dict[str, Any]:
        held = self.installation_permissions.get(
            slug, self.app_permissions.get(slug, {})
        )
        if slug in self.selected_installs:
            number = self.selected_installs[slug][0]
            return {
                "app_slug": slug,
                "id": number,
                "repository_selection": "selected",
                "permissions": held,
            }
        return {
            "app_slug": slug,
            "id": 77,
            "repository_selection": "all",
            "permissions": held,
        }
