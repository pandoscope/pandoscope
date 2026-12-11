"""
The account an org command acts as, checked before its first read of the org.

``gh`` may hold several accounts. The command names the one it acts as and the
one its commits carry on its first line. ``--as LOGIN`` picks one; without it,
several accounts are listed and asked for at a terminal, and refused without one.
The account must own the org and its token must hold the scopes the run needs.
Every refusal is one ``error:`` line naming the remedy, never a traceback.
``init org``, ``status org`` and ``apply org`` use this module.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pandoscope.org import forge
from pandoscope.org.forge import Run

HOST = "github.com"
# A scope the forge names, and the narrower scopes it includes.
IMPLIES = {
    "admin:org": ("write:org", "read:org"),
    "write:org": ("read:org",),
    "project": ("read:project",),
}
# The scopes ``status org`` reads with: private repositories, and the org's
# memberships, Actions variables and secrets (the forge wants admin:org for those).
STATUS_SCOPES = ("repo", "admin:org")
# ``apply org`` writes what ``status org`` reads, and pushes the stamps' workflows.
APPLY_SCOPES = ("repo", "admin:org", "workflow")
# ``apply org`` lists and creates the org's projects where it makes the board.
BOARD_SCOPES = ("project",)
# ``init org`` reads the org's memberships, plan and listing only.
INIT_SCOPES = ("repo", "read:org")
Ask = Callable[[str], str]
TokenRun = Callable[[str], Run]


@dataclass(frozen=True)
class Acting:
    """
    The account a run acts as.

    ``run`` runs a command as ``login``; ``env`` is what a reconciler needs
    in its environment to act as ``login`` too (empty for gh's active account).
    """

    login: str
    run: Run
    env: dict[str, str] = field(default_factory=dict)


def accounts(run: Run) -> list[tuple[str, bool]]:
    """
    Return each account ``gh`` holds for the forge, and whether it is the active one.

    Raises ValueError naming ``gh auth login`` when it holds none,
    and what ``run`` raises.
    """
    out = run(["gh", "auth", "status", "--json", "hosts", "--hostname", HOST], None)
    hosts = json.loads(out or "{}").get("hosts") or {}
    found = [
        (str(item["login"]), bool(item.get("active")))
        for item in hosts.get(HOST) or []
        if item.get("login")
    ]
    if not found:
        msg = f"gh holds no account for {HOST}: run `gh auth login -h {HOST}`"
        raise ValueError(msg)
    return found


def choose(given: str | None, held: list[tuple[str, bool]], ask: Ask | None) -> str:
    """
    Return the login to act as: ``given``, gh's only account, or the one asked for.

    ``ask`` None means there is no terminal.
    Raises ValueError for a ``given`` login gh does not hold,
    and, with several accounts, no ``given`` and no terminal, naming ``--as``;
    and for an answer that names none of them.
    """
    logins = [login for login, _ in held]
    if given is not None:
        if given not in logins:
            msg = (
                f"--as {given} refused: gh holds no account {given} for {HOST}"
                f" (it holds {', '.join(logins)}): run `gh auth login -h {HOST}` as it"
            )
            raise ValueError(msg)
        return given
    if len(held) == 1:
        return logins[0]
    listed = ", ".join(f"{login}{' (active)' * active}" for login, active in held)
    if ask is None:
        msg = (
            f"gh holds several accounts ({listed}) and there is no terminal to ask"
            " which one acts: pass --as LOGIN"
        )
        raise ValueError(msg)
    print(f"gh holds several accounts for {HOST}:")
    for number, (login, active) in enumerate(held, 1):
        print(f"  {number}. {login}{' (active)' * active}")
    answer = ask("act as (number or login): ").strip()
    if answer.isdigit() and 1 <= int(answer) <= len(held):
        return logins[int(answer) - 1]
    if answer in logins:
        return answer
    msg = f"{answer!r} names none of gh's accounts ({listed}); pass --as LOGIN"
    raise ValueError(msg)


def token_run(token: str) -> Run:
    """Return a run whose commands act with ``token`` (as ``GH_TOKEN``)."""

    def run(cmd: Sequence[str], cwd: Path | None = None) -> str:
        return forge.run(cmd, cwd, env={"GH_TOKEN": token})

    return run


def acting(
    given: str | None,
    *,
    run: Run,
    ask: Ask | None,
    as_token: TokenRun = token_run,
) -> Acting:
    """
    Return the account a run acts as, as ``choose`` picks it, checked against the forge.

    gh's active account acts through ``run``; another acts with its own token,
    read with ``gh auth token``, through ``as_token``.
    Raises ValueError as ``accounts`` and ``choose`` do,
    and when the forge names another login for that token;
    RuntimeError for a refused call, as one line (``one_line``).
    """
    try:
        held = accounts(run)
        login = choose(given, held, ask)
        if dict(held)[login]:
            found = Acting(login, run)
        else:
            token = run(
                ["gh", "auth", "token", "--hostname", HOST, "--user", login], None
            ).strip()
            found = Acting(login, as_token(token), {"GH_TOKEN": token})
        seen = forge.caller(found.run)
    except RuntimeError as error:
        raise RuntimeError(one_line(error, f"run `gh auth status -h {HOST}`")) from None
    if seen != login:
        msg = f"gh's token for {login} acts as {seen}: run `gh auth login -h {HOST}`"
        raise ValueError(msg)
    return found


def require_owner(org: str, account: Acting, command: str) -> None:
    """
    Refuse an account that is not an owner of ``org``.

    Raises ValueError naming ``--as`` when the forge does not show
    ``account`` as an owner (also for an org that does not exist);
    RuntimeError for a refused call, as one line.
    """
    try:
        owner = forge.owns(org, account.login, account.run)
    except RuntimeError as error:
        raise RuntimeError(one_line(error, f"act as an owner of {org}")) from None
    if not owner:
        msg = (
            f"{account.login} is not an owner of {org}, or {org} does not exist:"
            f" {command} acts as an owner of an org that exists;"
            " pass --as with an owner's login among gh's accounts"
        )
        raise ValueError(msg)


def require_scopes(account: Acting, needed: tuple[str, ...], command: str) -> None:
    """
    Refuse a token that lacks a scope of ``needed``, a broader scope counting.

    A token that names no scopes (fine-grained, or an app's) is not refused:
    its permissions are unknown until a read is refused.
    Raises ValueError naming each missing scope and ``gh auth refresh``;
    RuntimeError for a refused call, as one line.
    """
    try:
        scopes = forge.token_scopes(account.run)
    except RuntimeError as error:
        raise RuntimeError(one_line(error, f"run `gh auth status -h {HOST}`")) from None
    if scopes is None:
        return
    held = set(scopes)
    for scope in scopes:
        held.update(IMPLIES.get(scope, ()))
    missing = [scope for scope in needed if scope not in held]
    if missing:
        msg = (
            f"the token of {account.login} lacks {', '.join(missing)}, which {command}"
            f" needs: run `gh auth refresh -h {HOST} -s {','.join(missing)}`"
            f" as {account.login}"
        )
        raise ValueError(msg)


def first_line(account: Acting, agent: str | None) -> str:
    """Return the first line: whom the run acts as, and whom its commits carry."""
    carries = (
        f"{agent}, the org file's agent" if agent else "the agent the org file names"
    )
    return f"acting as {account.login} (gh); commits carry {carries}"


def one_line(error: Exception, remedy: str) -> str:
    """
    Return a failed forge call as one line: the call, the forge's answer, the remedy.

    ``forge.run`` words a failure over several lines; the last names the answer.
    """
    lines = [line for line in str(error).splitlines() if line.strip()]
    head = lines[0] if lines else str(error)
    call = head.split(": ", 1)[1] if ": " in head else head
    said = lines[-1].removeprefix("stderr:").strip() if len(lines) > 1 else ""
    answer = f": {said}" if said else ""
    return f"{call} was refused{answer}; {remedy}"
