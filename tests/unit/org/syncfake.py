"""
The fake forge's side of the reconcilers (#96): the reads it refuses, the writes.

``FakeForge`` asks ``answer`` first for every command. A read whose path matches
one of the forge's ``refuse`` globs fails as ``gh`` fails, with the reason it
names on stderr (none for ""). The reconcilers' repository-level writes change
the forge's state; each is recorded with a trailing ``-X``, so
``FakeForge.writes`` lists it. ``logged`` prints the writes as the gh stub of the
reconcilers' former bats suites journalled them.
"""

from __future__ import annotations

import fnmatch
import json
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .forgefake import FakeForge

# How the forge refuses, as gh prints it.
FORBIDDEN = "Resource not accessible by integration (HTTP 403)"
NOT_FOUND = "Not Found (HTTP 404)"
PLAN = (
    "Upgrade to GitHub Pro or make this repository public to enable this feature."
    " (HTTP 403)"
)


def answer(forge: FakeForge, cmd: tuple[str, ...]) -> str | None:
    """
    Answer a reconciler's write, refuse a refused read; None for anything else.

    Raises RuntimeError for a refused read, as ``forge.run`` raises.
    """
    if cmd[:2] == ("gh", "api") and "-X" in cmd:
        return _api_write(forge, cmd)
    if cmd[:2] == ("gh", "api"):
        check_refused(forge, cmd)
        return None
    repo_level = "--repo" in cmd
    if repo_level and cmd[:2] in (("gh", "variable"), ("gh", "secret")):
        _mark(forge, cmd)
        return _repo_write(forge, cmd)
    if repo_level and cmd[:2] == ("bash", "-c") and "gh secret set" in cmd[2]:
        _mark(forge, cmd)
        return _repo_write(forge, ("gh", "secret", "set", cmd[4], *cmd[6:]))
    return None


def check_refused(forge: FakeForge, cmd: tuple[str, ...]) -> None:
    """Raise as ``forge.run`` raises when the forge refuses the read ``cmd``."""
    path = next(arg for arg in cmd[2:] if not arg.startswith("--"))
    for glob, reason in forge.refuse.items():
        if fnmatch.fnmatchcase(path, glob):
            said = f"\nstderr: {reason}" if reason else "\nstderr: "
            raise RuntimeError(f"command failed (exit 1): gh api {path}{said}")


def _mark(forge: FakeForge, cmd: tuple[str, ...]) -> None:
    """Record ``cmd`` as a write: the call ``FakeForge`` recorded gets ``-X``."""
    if forge.calls and forge.calls[-1] == cmd:
        forge.calls[-1] = (*cmd, "-X")
    else:
        forge.calls.append((*cmd, "-X"))


def _repo_write(forge: FakeForge, cmd: tuple[str, ...]) -> str:
    """A variable set or deleted on a repository, or a secret set on one."""
    name = cmd[3]
    repo = forge.repos[cmd[cmd.index("--repo") + 1].split("/", 1)[1]]
    if cmd[1:3] == ("variable", "set"):
        if (repo.name, name) not in forge.dropped_repo:
            repo.variables[name] = cmd[cmd.index("--body") + 1]
    elif cmd[1:3] == ("variable", "delete"):
        repo.variables.pop(name, None)
    elif cmd[1:3] == ("secret", "set"):
        repo.secrets[name] = forge.stamp()
    else:
        msg = f"the fake forge does not know {cmd}"
        raise AssertionError(msg)
    return ""


def _api_write(forge: FakeForge, cmd: tuple[str, ...]) -> str:
    """A settings PATCH, a ruleset's POST, PUT or DELETE, a collaborator's PUT."""
    _mark(forge, cmd)
    method, path = cmd[cmd.index("-X") + 1], cmd[cmd.index("-X") + 2]
    parts = path.split("/")
    if parts[:3] == ["orgs", forge.owner, "memberships"] and method == "PUT":
        forge.members.setdefault(parts[3], "member")
        if forge.invitations_pending:
            forge.pending.add(parts[3])
        return json.dumps(
            {"state": "pending" if parts[3] in forge.pending else "active"}
        )
    if parts[0] != "repos" or parts[1] != forge.owner:
        return ""
    repo = forge.repos[parts[2]]
    tail = parts[3:]
    if method == "PATCH" and not tail:
        flag = "-F" if "-F" in cmd else "-f"
        key, _, value = cmd[cmd.index(flag) + 1].partition("=")
        repo.settings[key] = value == "true" if flag == "-F" else value
    elif tail[:1] == ["rulesets"] and method in ("POST", "PUT"):
        body = json.loads(Path(cmd[cmd.index("--input") + 1]).read_text())
        number = int(tail[1]) if method == "PUT" else max([100, *repo.rulesets]) + 1
        repo.rulesets[number] = body
    elif tail[:1] == ["rulesets"] and method == "DELETE":
        del repo.rulesets[int(tail[1])]
    elif tail[:1] == ["collaborators"] and method == "PUT":
        repo.collaborators[tail[1]] = cmd[cmd.index("-f") + 1].split("=", 1)[1]
    else:
        msg = f"the fake forge does not know {cmd}"
        raise AssertionError(msg)
    return ""


def logged(forge: FakeForge) -> list[str]:
    """
    Return the forge's writes, one line each, as the gh stub journalled them.

    ``api PATCH repos/o/vault -F has_wiki=false``,
    ``variable set FLAG --repo o/vault --body on``,
    ``secret set KEY --repo o/vault``.
    """
    lines = []
    for cmd in forge.writes():
        # A trailing -X is the fake's mark; gh's own -X is never last.
        words = list(cmd[:-1] if cmd[-1] == "-X" else cmd)
        if words[:2] == ["bash", "-c"]:
            words = ["gh", "secret", "set", words[4], *words[6:]]
        if words[:3] == ["gh", "api", "-X"]:
            words = ["gh", "api", *words[3:]]
        lines.append(" ".join(word for word in words[1:] if word != "--silent"))
    return lines
