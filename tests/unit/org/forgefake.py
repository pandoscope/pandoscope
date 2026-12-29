"""
A stateful fake forge for status and apply, end to end (#77).

It answers the gh and git commands the per-repo steps, the check and the snapshot
run, and changes its state on the writes: a create, a push, a reconcile.
Org ``o`` is on GitHub Free: a private repository holds no rulesets.
"""

from __future__ import annotations

import base64
import json
import shutil
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pandoscope.org.seed import ANSWERS_FILE

from . import syncfake
from .fakes import TEMPLATE_REFS
from .metafixture import AGENT_ID, AGENT_KEY

LOGIN = "principal"
NOT_FOUND = "stderr: Not Found (HTTP 404)"
FREE_PLAN = "stderr: Upgrade to GitHub Pro or make this repository public (HTTP 403)"
NOT_ADMIN = "stderr: Must have admin rights to Repository. (HTTP 404)"
NOT_ADMIN_403 = "stderr: Must have admin rights to Repository. (HTTP 403)"
# What meta's reconcilers print when a read they cannot do without is refused.
CANNOT_READ = (
    "error: cannot read orgs/o/actions/variables (the org's variables)"
    " with this token; nothing was checked"
)


@dataclass
class LiveRepo:
    """One repository as the fake forge holds it."""

    name: str
    private: bool
    description: str
    branches: list[str] = field(default_factory=list)
    settings: dict[str, Any] = field(default_factory=dict)
    variables: dict[str, str] = field(default_factory=dict)
    secrets: dict[str, str] = field(default_factory=dict)
    collaborators: dict[str, str] = field(default_factory=dict)
    # The repository's id, whether it is archived, and its rulesets' bodies by id.
    id: int = 7
    archived: bool = False
    rulesets: dict[int, dict[str, Any]] = field(default_factory=dict)
    # The logins invited to the repository who have not accepted yet.
    invited: list[str] = field(default_factory=list)

    def object(self, owner: str) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "full_name": f"{owner}/{self.name}",
            "private": self.private,
            "visibility": "private" if self.private else "public",
            "description": self.description,
            "default_branch": "main",
            "pushed_at": "2026-11-30T10:00:00Z",
            "stargazers_count": 0,
            "size": 3,
            "has_wiki": True,
            "allow_auto_merge": False,
            **self.settings,
        }


class FakeForge:
    """
    Answer commands from the state of org ``o``; record every command.

    ``hooks_fail`` makes the stamp's own hooks fail; ``offline`` refuses every gh call.
    """

    def __init__(self, owner: str = "o") -> None:
        self.owner = owner
        self.repos: dict[str, LiveRepo] = {}
        self.calls: list[tuple[str, ...]] = []
        self.hooks_fail = False
        self.offline = False
        self.tick = 0
        # File contents the forge answers: "<owner>/<repo>/<path>" to text.
        self.files: dict[str, str] = {}
        self.members = {"helper-bot": "member"}
        # The members who have not accepted their invitation to the org yet,
        # and whether an invitation the forge makes stays so.
        self.pending: set[str] = set()
        self.invitations_pending = True
        self.base_permission = "write"
        # The config repository o/meta: its open pull requests, the checks on
        # each commit (name to success, failure or pending), and the newest commit
        # of its default branch, main.
        self.config = "meta"
        self.pulls: list[dict[str, Any]] = []
        self.checks: dict[str, dict[str, str]] = {}
        self.default_head: str | None = None
        # The org's plan, as the org object names it to an owner; None hides it.
        self.plan: str | None = "free"
        # The reads under a repository this login may not do, as "hooks",
        # and the forge's answer to them.
        self.refused: set[str] = set()
        self.refusal = NOT_ADMIN_403
        # Each account's SSH signing keys on the forge, and its id.
        self.signing_keys: dict[str, list[str]] = {"helper-bot": [AGENT_KEY]}
        self.ids = {"helper-bot": AGENT_ID}
        # The stamp commits made, as the commands that made them.
        self.commits: list[tuple[str, ...]] = []
        # Whether ssh-keygen can sign with the agent's key: its private half
        # is loaded in ssh-agent.
        self.loadable = True
        # The programs that hold the agent's key: a gpg.ssh.program
        # not among them cannot sign with it.
        self.signers = {"ssh-keygen"}
        # The repository-level variable writes the forge accepts and drops,
        # as (repository, variable) pairs (``syncfake``).
        self.dropped_repo: set[tuple[str, str]] = set()
        # The OAuth scopes of gh's token; None for a token that names none.
        self.scopes: list[str] | None = ["repo", "read:org", "workflow"]
        # Each repository's first commit on main: its author's login and whether
        # the forge verified it; by default the agent's signed stamp.
        self.first_commits: dict[str, tuple[str | None, bool]] = {}
        # The reads the forge refuses, by a glob of their path: the reason
        # gh prints, "" for none (``syncfake``).
        self.refuse: dict[str, str] = {}

    def __call__(self, cmd: Sequence[str], cwd: Path | None = None) -> str:
        cmd = tuple(cmd)
        self.calls.append(cmd)
        if cmd[0] == "gh" and self.offline:
            raise RuntimeError(f"command failed (exit 1): gh\nstderr: {LOGIN} offline")
        answer = syncfake.answer(self, cmd)
        if answer is not None:
            return answer
        if cmd[:2] == ("git", "ls-remote"):
            return "".join(
                f"{sha}\t{name}\n"
                for name, sha in TEMPLATE_REFS.items()
                if name in cmd[3:]
            )
        if cmd[:3] == ("git", "init", "-b"):
            Path(cmd[4]).mkdir(parents=True)
            return ""
        if cmd[:3] == ("prek", "run", "--all-files"):
            if self.hooks_fail:
                msg = "command failed (exit 1)\nstdout: disambiguate --lint....Failed"
                raise RuntimeError(msg)
            return ""
        if cmd[0] == "git" and "push" in cmd:
            name = cmd[-2].removesuffix(".git").rsplit("/", 1)[1]
            self.repos[name].branches = ["main"]
            if cwd and (cwd / ANSWERS_FILE).is_file():  # main now holds the stamp
                self.files[self.answers_key(name)] = (cwd / ANSWERS_FILE).read_text()
            return ""
        if cmd[0] == "git" and "commit" in cmd:
            self.commits.append(cmd)
            return ""
        if cmd[:3] == ("git", "log", "-1") and self.commits:
            return self._made(self.commits[-1])
        if cmd[:3] == ("git", "cat-file", "-p") and self.commits:
            signed = "-S" in self.commits[-1]
            return "tree t\n" + ("gpgsig -----BEGIN SSH SIGNATURE-----\n" * signed)
        if cmd[0] == "git":
            return ""
        if cmd[1:3] == ("-Y", "sign"):
            if not self.loadable or cmd[0] not in self.signers:
                msg = f"command failed (exit 255): {' '.join(cmd)}"
                msg += "\nstderr: Couldn't find key in agent: agent refused operation"
                raise RuntimeError(msg)
            return ""
        if cmd[:3] == ("gh", "repo", "create"):
            name = cmd[3].split("/", 1)[1]
            self.repos[name] = LiveRepo(name, "--private" in cmd, cmd[6])
            return ""
        if cmd[:2] == ("gh", "api"):
            return self._api(list(cmd[2:]))
        msg = f"the fake forge does not know {cmd}"
        raise AssertionError(msg)

    @staticmethod
    def _made(commit: tuple[str, ...]) -> str:
        """Who made ``commit``, as ``git log -1`` prints author and committer."""
        given = dict(arg.split("=", 1) for arg in commit if arg.startswith("user."))
        name = given.get("user.name", "runner")
        email = given.get("user.email", "runner@example.com")
        return f"{name} <{email}>\n{name} <{email}>\n"

    def answers_key(self, name: str) -> str:
        """The ``files`` key of ``name``'s copier answers file."""
        return f"{self.owner}/{name}/{ANSWERS_FILE}"

    def hold_stamp(self, name: str, subtemplate: str = "template") -> None:
        """Let ``name``'s main hold the answers file a stamp of it records."""
        answers = f"agentic_subtemplate: {subtemplate}\n"
        self.files[self.answers_key(name)] = answers

    def stamp(self) -> str:
        """
        Return the update time of a secret written now, as the forge names it.

        The forge stamps a write with its own time, so a secret file changed
        before the write is never newer than the copy it made; each write is a
        second later than the last, so two writes in one test are told apart.
        """
        self.tick += 1
        now = datetime.now(UTC).replace(microsecond=0) + timedelta(seconds=self.tick)
        return now.strftime("%Y-%m-%dT%H:%M:%SZ")

    def writes(self) -> list[tuple[str, ...]]:
        """Return the commands that change the forge."""
        return [
            cmd
            for cmd in self.calls
            if cmd[:3] == ("gh", "repo", "create")
            or (cmd[0] == "git" and "push" in cmd)
            or "-X" in cmd
        ]

    def _api(self, args: list[str]) -> str:
        args = [arg for arg in args if arg not in ("--paginate", "--slurp")]
        path, rest = args[0], args[1:]
        if path == "user":
            return f"{LOGIN}\n"
        if args[0] == "--include" and "/commits?" in args[1]:
            name = args[1].split("/")[2]
            author, verified = self.first_commits.get(name, ("helper-bot", True))
            commit = {
                "sha": "f" * 40,
                "author": {"login": author} if author else None,
                "commit": {"verification": {"verified": verified}},
            }
            return "HTTP/2.0 200 OK\n\n" + json.dumps([commit])
        if args == ["--include", "user"]:
            named = [] if self.scopes is None else [", ".join(self.scopes)]
            headers = [f"X-Oauth-Scopes: {scopes}" for scopes in named]
            return "\n".join(
                ["HTTP/2.0 200 OK", *headers, "", f'{{"login": "{LOGIN}"}}']
            )
        if path.startswith("users/"):
            login, _, section = path.removeprefix("users/").partition("/")
            if section == "ssh_signing_keys":
                keys = self.signing_keys.get(login, [])
                return json.dumps([{"id": n, "key": k} for n, k in enumerate(keys)])
            return f"{self.ids[login]}\n"
        if path.startswith("orgs/"):
            return self._org(path.split("?")[0].split("/")[1:], rest)
        if "/contents/" in path:
            key = path.split("?")[0].removeprefix("repos/").replace("/contents", "")
            if key not in self.files:
                msg = f"command failed (exit 1): gh api {path}\n{NOT_FOUND}"
                raise RuntimeError(msg)
            encoded = base64.b64encode(self.files[key].encode()).decode()
            return json.dumps({"content": encoded, "encoding": "base64"})
        parts = path.split("?")[0].split("/")
        owner, name = parts[1], parts[2]
        config = parts[3:4] in (["pulls"], ["commits"]) or parts[3:] == [
            "branches",
            "main",
        ]
        if owner == self.owner and name == self.config and config:
            return self._config(path, parts[3:])
        repo = self.repos.get(name) if owner == self.owner else None
        if repo is None:
            raise RuntimeError(f"command failed (exit 1): gh api {path}\n{NOT_FOUND}")
        tail = parts[3:]
        if "/".join(tail) in self.refused:
            raise RuntimeError(
                f"command failed (exit 1): gh api {path}\n{self.refusal}"
            )
        if not tail:
            if rest == ["--jq", ".name"]:
                return f"{name}\n"
            if rest and rest[0] == "--jq":
                return f"{repo.object(owner)['visibility']} main\n"
            return json.dumps(repo.object(owner))
        if tail == ["branches"]:
            return "".join(f"{branch}\n" for branch in repo.branches)
        if tail[0] == "rulesets" and repo.private:
            raise RuntimeError(f"command failed (exit 1): gh api {path}\n{FREE_PLAN}")
        if tail[0] == "collaborators" and len(tail) == 3:
            held = self.permission(repo, tail[1])
            if rest and rest[0] == "--jq":
                return f"{held}\n"
            return json.dumps({"permission": held})
        return json.dumps(self._listing(repo, tail))

    def permission(self, repo: LiveRepo, login: str) -> str:
        """
        What ``login`` holds on ``repo``, as the forge's permission endpoint says.

        An org owner admin; a direct collaborator its role; an active member
        the org's base permission; anyone else none.
        """
        if self.members.get(login) == "admin":
            return "admin"
        if login in repo.collaborators:
            role = repo.collaborators[login]
            return {"push": "write", "pull": "read"}.get(role, role)
        if login in self.members and login not in self.pending:
            return self.base_permission
        return "none"

    def _config(self, path: str, tail: list[str]) -> str:
        """Answer for the config repository's branches, pull requests and checks."""
        if tail == ["branches", "main"] and self.default_head:
            return json.dumps({"name": "main", "commit": {"sha": self.default_head}})
        if tail == ["pulls"]:
            query = path.split("?", 1)[1] if "?" in path else ""
            fields = dict(item.split("=", 1) for item in query.split("&") if item)
            if "head" not in fields:
                return json.dumps([self.pulls])
            ref = fields["head"].split(":", 1)[1]
            found = [pull for pull in self.pulls if pull["head"]["ref"] == ref]
            return json.dumps([found])
        if len(tail) == 3 and tail[0] == "pulls" and tail[2] == "files":
            pull = next(p for p in self.pulls if str(p["number"]) == tail[1])
            return json.dumps([pull.get("files", [])])
        if len(tail) == 3 and tail[0] == "commits" and tail[2] == "check-runs":
            runs = [
                {
                    "name": name,
                    "status": "in_progress" if state == "pending" else "completed",
                    "conclusion": None if state == "pending" else state,
                }
                for name, state in self.checks.get(tail[1], {}).items()
            ]
            return json.dumps([{"total_count": len(runs), "check_runs": runs}])
        if len(tail) == 3 and tail[0] == "commits" and tail[2] == "check-suites":
            # One workflow's suite holds every check: running while one is pending.
            states = self.checks.get(tail[1], {}).values()
            status = "in_progress" if "pending" in states else "completed"
            app = {"slug": "github-actions", "name": "GitHub Actions"}
            suites = [{"id": 7, "status": status, "app": app}] if states else []
            return json.dumps([{"total_count": len(suites), "check_suites": suites}])
        if len(tail) == 3 and tail[0] == "commits" and tail[2] == "status":
            return json.dumps([{"state": "pending", "statuses": []}])
        raise RuntimeError(f"command failed (exit 1): gh api {path}\n{NOT_FOUND}")

    def _org(self, parts: list[str], rest: list[str]) -> str:
        if parts[0] != self.owner:
            raise RuntimeError(f"command failed (exit 1): gh api orgs\n{NOT_FOUND}")
        if parts[1:] == []:
            found: dict[str, Any] = {
                "login": self.owner,
                "default_repository_permission": self.base_permission,
            }
            if self.plan is not None:
                found["plan"] = {"name": self.plan}
            return json.dumps(found)
        if parts[1:] == ["repos"]:
            if rest == ["--jq", ".[].name"]:
                return "".join(f"{name}\n" for name in self.repos)
            items = [
                {
                    "name": r.name,
                    "description": r.description,
                    "private": r.private,
                    "visibility": "private" if r.private else "public",
                    "archived": r.archived,
                    "id": r.id,
                }
                for r in self.repos.values()
            ]
            return json.dumps([items])
        if parts[1:] == ["members"]:
            owners = [login for login, role in self.members.items() if role == "admin"]
            return json.dumps([[{"login": login} for login in owners]])
        if parts[1] == "memberships" and parts[2] in self.members:
            state = "pending" if parts[2] in self.pending else "active"
            if rest == ["--jq", ".role"]:
                return f"{self.members[parts[2]]}\n"
            if rest == ["--jq", ".state"]:
                return f"{state}\n"
            return json.dumps({"state": state, "role": self.members[parts[2]]})
        raise RuntimeError(f"command failed (exit 1): gh api orgs\n{NOT_FOUND}")

    def _listing(self, repo: LiveRepo, tail: list[str]) -> Any:
        if tail == ["actions", "variables"]:
            items = [{"name": k, "value": v} for k, v in repo.variables.items()]
            return [{"total_count": len(items), "variables": items}]
        if tail == ["actions", "secrets"]:
            items = [{"name": k, "updated_at": v} for k, v in repo.secrets.items()]
            return [{"total_count": len(items), "secrets": items}]
        if tail == ["collaborators"]:
            return [
                [{"login": k, "role_name": v} for k, v in repo.collaborators.items()]
            ]
        if tail == ["invitations"]:
            return [
                [
                    {"id": 40 + n, "invitee": {"login": login}}
                    for n, login in enumerate(repo.invited)
                ]
            ]
        if tail == ["environments"]:
            return [{"total_count": 0, "environments": []}]
        if tail == ["hooks"]:
            return [[]]
        if tail == ["actions", "permissions"]:
            return {"enabled": True, "allowed_actions": "all"}
        if tail == ["rulesets"]:
            return [[{"id": n, "name": b["name"]} for n, b in repo.rulesets.items()]]
        if tail[0] == "rulesets" and int(tail[1]) in repo.rulesets:
            return {**repo.rulesets[int(tail[1])], "id": int(tail[1])}
        msg = f"the fake forge does not know repos/.../{'/'.join(tail)}"
        raise AssertionError(msg)


class ForgeExec:
    """
    Meta's reconcilers against the fake forge.

    A credentials run that is not dry places the conf's credentials on the narrowed
    repository.
    """

    def __init__(self, forge: FakeForge) -> None:
        self.forge = forge
        self.calls: list[tuple[list[str], dict[str, str]]] = []
        # What a script prints on a dry run, keyed by its file name; it then exits 1.
        self.dry_out: dict[str, str] = {}
        # What a script prints on a run that is not dry, keyed by its file name;
        # it then exits 0, as a run that fixed what it printed.
        self.out: dict[str, str] = {}
        # The scripts whose reads are refused: they print CANNOT_READ and exit 2.
        self.refused: set[str] = set()

    def __call__(self, cmd: list[str], env: dict[str, str]) -> tuple[int, str]:
        self.calls.append((cmd, env))
        name = env["SYNC_REPOS"].removeprefix("only:")
        script = Path(cmd[1]).name
        if script in self.refused:
            return 2, f"{CANNOT_READ}\n"
        if "--dry-run" in cmd and script in self.dry_out:
            return 1, self.dry_out[script]
        if "--dry-run" not in cmd and script in self.out:
            return 0, self.out[script]
        if "--dry-run" in cmd or script != "sync-gh-actions-credentials.sh":
            return 0, ""
        repo = self.forge.repos[name]
        self.forge.tick += 1
        repo.variables.setdefault("LABELS_SYNC_ENABLED", "true")
        repo.secrets.setdefault(
            "LABELS_TOKEN", f"2026-11-30T12:00:{self.forge.tick:02}Z"
        )
        return 0, ""


def no_stamp_dir(directory: str) -> None:
    """Remove a stamp directory a failed run left, as the owner would."""
    shutil.rmtree(directory, ignore_errors=True)
