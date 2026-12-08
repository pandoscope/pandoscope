"""The forge side of the org and repo commands: look up and create repos with gh."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from pandoscope.org.plan import Repo

Run = Callable[[Sequence[str], Path | None], str]


class CommandNotFound(RuntimeError):
    """The command a run names is not installed on this host."""


def run(
    cmd: Sequence[str],
    cwd: Path | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> str:
    """
    Run ``cmd`` in ``cwd`` and return its stdout.

    ``env`` is set over the process environment, as a token ``gh`` acts with.

    Raises RuntimeError naming the command, directory, exit code, stdout and stderr
    when the command exits non-zero,
    and CommandNotFound when the command is not installed.
    """
    try:
        done = subprocess.run(  # noqa: S603 - commands are built here, not from input
            list(cmd),
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
            env={**os.environ, **env} if env else None,
        )
    except FileNotFoundError as error:
        if error.filename != cmd[0]:
            raise
        msg = f"command not found: {cmd[0]}, which `{' '.join(cmd)}` needs"
        raise CommandNotFound(msg) from error
    except subprocess.CalledProcessError as error:
        # Some tools report on stdout: prek names its failing hooks there.
        stdout = error.stdout.strip()
        msg = (
            f"command failed (exit {error.returncode}) in cwd={cwd}: {' '.join(cmd)}"
            + (f"\nstdout: {stdout}" if stdout else "")
            + f"\nstderr: {error.stderr.strip()}"
        )
        raise RuntimeError(msg) from error
    return done.stdout


def create_repo(org: str, repo: Repo, run: Run) -> None:
    """
    Create ``repo`` under ``org``.

    A stamped repo starts empty, so its stamp is the first commit on main.
    An unstamped repo gets a README, so it has a main branch at all.
    """
    cmd = [
        "gh",
        "repo",
        "create",
        f"{org}/{repo.name}",
        "--private" if repo.private else "--public",
        "--description",
        repo.purpose,
    ]
    if not repo.stamped:
        cmd.append("--add-readme")
    run(cmd, None)


def find_board(org: str, run: Run) -> tuple[str | None, str]:
    """
    Return the URL of ``org``'s project board and how it was found, creating none.

    The org variable PROJECT_BOARD_URL records the board the workflows file into.
    A recorded board is kept ("recorded");
    without one, the org's only open project is adopted ("adopted");
    with no open project there is no board (None, "none").
    Raises ValueError listing the open projects when there are several,
    because choosing between them is the principal's call,
    and what ``run`` raises.
    """
    recorded = run(
        [
            "gh",
            "api",
            f"orgs/{org}/actions/variables",
            "--paginate",
            "--jq",
            '.variables[] | select(.name == "PROJECT_BOARD_URL") | .value',
        ],
        None,
    ).strip()
    if recorded:
        return recorded, "recorded"
    projects = run(
        [
            "gh",
            "project",
            "list",
            "--owner",
            org,
            "--limit",
            "100",
            "--format",
            "json",
            "--jq",
            '.projects[] | select(.closed | not) | "\\(.url)\\t\\(.title)"',
        ],
        None,
    ).splitlines()
    if len(projects) == 1:
        return projects[0].split("\t")[0], "adopted"
    if len(projects) > 1:
        listing = "\n".join(f"  {line}" for line in projects)
        msg = (
            f"org={org!r} has no recorded board and {len(projects)} open projects;"
            f" pass --board-url with one of them:\n{listing}"
        )
        raise ValueError(msg)
    return None, "none"


def ensure_board(org: str, run: Run, *, dry_run: bool) -> tuple[str | None, str]:
    """
    Return the URL of ``org``'s project board and how it was found or made.

    As ``find_board``, except that an org with no open project
    gets one titled after the org:
    "created", or "would create" under ``dry_run``, with no URL yet.
    Raises what ``find_board`` raises.
    """
    url, event = find_board(org, run)
    if url is not None:
        return url, event
    if dry_run:
        return None, "would create"
    created = run(
        [
            "gh",
            "project",
            "create",
            "--owner",
            org,
            "--title",
            org,
            "--format",
            "json",
            "--jq",
            ".url",
        ],
        None,
    )
    return created.strip(), "created"


def record_board(org: str, url: str | None, run: Run, *, dry_run: bool) -> str:
    """
    Record ``url`` as ``org``'s board in the org variable PROJECT_BOARD_URL.

    Returns what it did, as a line ``org init`` prints:
    an equal value is left alone and said so; a dry run says it would set it,
    and ``url`` None under ``dry_run`` is the board a dry run would create.
    The variable is visible to every repository of the org,
    as meta's credentials sync sets an ``all`` scope
    (scripts/lib/gh-credentials-org.sh).
    Raises ValueError for ``url`` None outside a dry run,
    and what ``run`` raises for anything but an absent variable.
    """
    if url is None:
        if dry_run:
            return "PROJECT_BOARD_URL: would set to the board it would create"
        msg = f"org={org!r} has no board to record in PROJECT_BOARD_URL"
        raise ValueError(msg)
    try:
        held = run(
            [
                "gh",
                "api",
                f"orgs/{org}/actions/variables/PROJECT_BOARD_URL",
                "--jq",
                ".value",
            ],
            None,
        ).strip()
    except RuntimeError as error:
        if "HTTP 404" not in str(error):
            raise
        held = ""
    if held == url:
        return f"PROJECT_BOARD_URL: holds {url} already; left as it is"
    if dry_run:
        return f"PROJECT_BOARD_URL: would set to {url}"
    run(
        [
            "gh",
            "variable",
            "set",
            "PROJECT_BOARD_URL",
            "--org",
            org,
            "--body",
            url,
            "--visibility",
            "all",
        ],
        None,
    )
    return f"PROJECT_BOARD_URL: set to {url}"


def caller(run: Run) -> str:
    """Return the login gh acts as; raises what ``run`` raises."""
    return run(["gh", "api", "user", "--jq", ".login"], None).strip()


def owns(owner: str, login: str, run: Run) -> bool:
    """
    Return whether ``login`` is an owner of the org ``owner``.

    False for a member, for a login the org's memberships do not show,
    and for an ``owner`` that is a user account (the forge answers 404 or 403).
    Raises what ``run`` raises for any other refusal.
    """
    try:
        role = run(
            ["gh", "api", f"orgs/{owner}/memberships/{login}", "--jq", ".role"], None
        )
    except RuntimeError as error:
        if "HTTP 404" in str(error) or "HTTP 403" in str(error):
            return False
        raise
    return role.strip() == "admin"


def unseen(owner: str, login: str, run: Run) -> str:
    """
    Say what a repository of ``owner`` that ``login`` does not see is.

    An owner of the org sees every repository of it, so for one it is absent;
    for anyone else it is absent, or private and unreadable.
    Raises what ``owns`` raises.
    """
    if owns(owner, login, run):
        return f"absent: an owner of {owner} sees every repository of it"
    return "absent, or private and unreadable"


def token_scopes(run: Run) -> list[str] | None:
    """
    Return the OAuth scopes of the token gh uses, as the forge names them.

    None when the forge names none: a fine-grained or an app token,
    whose permissions no header states.
    Raises what ``run`` raises.
    """
    out = run(["gh", "api", "--include", "user"], None)
    for line in out.splitlines():
        if not line.strip():
            break
        name, _, value = line.partition(":")
        if name.strip().lower() == "x-oauth-scopes":
            return [scope.strip() for scope in value.split(",") if scope.strip()]
    return None


def repo_present(owner: str, name: str, run: Run) -> bool:
    """
    Return whether the caller sees ``owner/name``; ``owner`` is an org or a user.

    A repo the caller does not see is absent, or private and unreadable to the caller:
    the forge answers "not found" for both.
    Raises what ``run`` raises for any answer but "not found",
    so a missing permission is never read as an absent repo,
    and ValueError when the lookup answers with anything but the repo's name.
    """
    try:
        out = run(["gh", "api", f"repos/{owner}/{name}", "--jq", ".name"], None)
    except RuntimeError as error:
        if "HTTP 404" in str(error):
            return False
        raise
    if out.strip().lower() != name.lower():
        msg = f"looking up {owner}/{name} answered {out.strip()!r}, not the repo's name"
        raise ValueError(msg)
    return True


def branches(owner: str, name: str, run: Run) -> list[str]:
    """Return the names of ``owner/name``'s branches; an empty repo has none."""
    out = run(
        [
            "gh",
            "api",
            f"repos/{owner}/{name}/branches",
            "--paginate",
            "--jq",
            ".[].name",
        ],
        None,
    )
    return [line for line in out.splitlines() if line]


def org_repos(org: str, run: Run) -> list[str]:
    """
    Return the name of every repository in ``org``'s live listing that the caller sees.

    Raises what ``run`` raises.
    """
    out = run(
        [
            "gh",
            "api",
            "--paginate",
            f"orgs/{org}/repos?per_page=100",
            "--jq",
            ".[].name",
        ],
        None,
    )
    return [line for line in out.splitlines() if line]
