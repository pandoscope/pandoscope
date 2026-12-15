"""``pandoscope order place``: place a waybill order (pandoscope#27)."""

from __future__ import annotations

import json
import re
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import yaml

from pandoscope.org.forge import run
from pandoscope.reinset.order import (
    ShortcodeError,
    find_shortcodes,
    load_shortcodes,
)
from pandoscope.reinset.order_check import run_order_check
from pandoscope.reinset.order_name import order_name, repeat_step, step_of

# Opens the order's pull request: the waybill's `owner/repo`, the head branch,
# the base branch, the title and the body. Returns the pull request's URL.
OpenPull = Callable[[str, str, str, str, str], str]

REMOTE = "origin"
ORDERS = "orders"
BRANCH = "order/"
NOTHING_PLACED = "Nothing was placed."
# The last two parts of a remote URL, as `owner/repo`, with or without `.git`.
_REPO = re.compile(r"([^/:]+)/([^/:]+?)(?:\.git)?/?$")


def place_order(
    fields: Mapping[str, Any],
    waybill: Path,
    *,
    step: int,
    dry_run: bool,
    session_url: str | None,
    open_pull: OpenPull,
) -> int:
    """
    Place the order with ``fields`` in the waybill clone ``waybill``.

    ``fields`` holds every field of the order but its ``id``.
    The command computes the name at ``step``.
    When the remote holds an order branch of the same role, pass, tier,
    subject and step, the name takes the next repeat letter, as
    ``repeat_step`` gives it.
    It writes the order file in a scratch folder and runs the order check on it.
    With ``dry_run``, it prints the name and the file and stops there.
    Otherwise it creates the branch ``order/<name>`` from the waybill's default
    branch, commits ``orders/<name>.yml``, pushes, and opens the pull request
    with ``open_pull``.
    ``session_url``, when set, goes into the commit and the pull request body.
    Returns 0 when the order is placed or the dry run passes,
    and 1 when the check fails or a refusal stops the command,
    with nothing written to the waybill.
    Refusals: a clone with uncommitted changes (not on a dry run),
    a waybill without its one shortcodes file,
    a step whose every repeat letter is taken on the remote,
    and a branch ``order/<name>`` that exists already in the clone.
    Raises RuntimeError with git's output when a git command fails,
    KeyError when the role has no name pattern,
    and ValueError when ``step`` is below 1.
    """
    if step < 1:
        msg = f"order place: the step is a whole number from 1, and got {step}"
        raise ValueError(msg)
    if not dry_run:
        dirty = run(["git", "status", "--porcelain"], waybill)
        if dirty:
            print(
                f"order place: the waybill clone {waybill} has uncommitted changes:\n"
                f"{dirty}Commit or stash them, then place the order again. "
                f"{NOTHING_PLACED}"
            )
            return 1
    try:
        source = find_shortcodes(waybill)
        shortcodes = load_shortcodes(source)
    except ShortcodeError as error:
        print(f"order place: cannot place: {error}. {NOTHING_PLACED}")
        return 1
    remote_names = _remote_order_names(waybill)
    steps = [step_of(name, fields, shortcodes) for name in remote_names]
    try:
        text_of_step = repeat_step(step, [found for found in steps if found])
    except ValueError as error:
        print(f"order place: {error}; give another step with --step. {NOTHING_PLACED}")
        return 1
    name = order_name(fields, shortcodes, text_of_step)
    text = yaml.safe_dump({"id": name, **fields}, sort_keys=False)
    with tempfile.TemporaryDirectory(prefix="order-place-") as scratch:
        if not _check(Path(scratch), waybill, name, text):
            print(f"order place: the order check refused {name}. {NOTHING_PLACED}")
            return 1
    branch = f"{BRANCH}{name}"
    taken = _taken(waybill, branch)
    if taken:
        print(f"order place: {taken} {NOTHING_PLACED}")
        return 1
    if dry_run:
        print(f"order place: {name}")
        print(text, end="")
        return 0
    repo = _repo_of(waybill)
    default = _default_branch(waybill)
    run(["git", "fetch", REMOTE, f"refs/heads/{default}"], waybill)
    run(["git", "switch", "--no-track", "-c", branch, "FETCH_HEAD"], waybill)
    order = Path(ORDERS) / f"{name}.yml"
    (waybill / ORDERS).mkdir(exist_ok=True)
    (waybill / order).write_text(text)
    run(["git", "add", str(order)], waybill)
    run(["git", "commit", "-m", _message(name, fields, session_url)], waybill)
    run(["git", "push", "-u", REMOTE, branch], waybill)
    url = open_pull(
        repo, branch, default, f"order: {name}", _body(name, fields, session_url)
    )
    print(f"order place: placed {name}: {url}")
    return 0


def open_pull_request(repo: str, head: str, base: str, title: str, body: str) -> str:
    """
    Open a pull request in ``repo`` from ``head`` onto ``base`` with ``gh api``.

    Returns the pull request's URL.
    Raises RuntimeError with gh's output when the call fails.
    """
    out = run(
        [
            "gh",
            "api",
            "-X",
            "POST",
            f"repos/{repo}/pulls",
            "-f",
            f"title={title}",
            "-f",
            f"head={head}",
            "-f",
            f"base={base}",
            "-f",
            f"body={body}",
        ]
    )
    return str(json.loads(out)["html_url"])


def _check(scratch: Path, waybill: Path, name: str, text: str) -> bool:
    """
    Run the order check on ``text`` as ``orders/<name>.yml`` in ``scratch``.

    The check reads the waybill clone ``waybill`` for the shortcodes,
    and for a fix order's work list. Returns whether the check passes.
    """
    # DECISION: the check reads the clone's checkout, as `order check` reads
    # the checkout that holds the order: a fix order's disposition entries
    # come from the clone's work tree, and a review's result from that tree
    # or from the review's branch at the remote. A clone behind the remote's
    # default branch can miss an entry that the pull request's check sees;
    # the refusal then names the folder it read.
    (scratch / ORDERS).mkdir()
    # DECISION: a slash in a field puts a slash in the name, which no file
    # name holds. The file takes the name with each slash written `%2F`, so
    # the check still runs and prints its message on the field; it then also
    # says that the id differs from the file name. Valid fields never give a
    # slash, since every field that enters the name has a pattern without one.
    path = scratch / ORDERS / f"{name.replace('/', '%2F')}.yml"
    path.write_text(text)
    return run_order_check([str(path)], waybill) == 0


def _remote_order_names(waybill: Path) -> list[str]:
    """Return the names of the remote's order branches, without ``order/``."""
    out = run(["git", "ls-remote", "--heads", REMOTE, f"refs/heads/{BRANCH}*"], waybill)
    prefix = f"refs/heads/{BRANCH}"
    refs = [line.split("\t", 1)[1] for line in out.splitlines() if "\t" in line]
    return [ref.removeprefix(prefix) for ref in refs if ref.startswith(prefix)]


def _taken(waybill: Path, branch: str) -> str:
    """
    Return why ``branch`` cannot be placed, or an empty text when it can.

    The remote holds no branch of the computed name, since its repeat letter
    is past every letter there; a branch left in the clone by an earlier run can.
    """
    if run(["git", "branch", "--list", branch], waybill):
        return (
            f"the branch {branch} exists already in the waybill clone {waybill}; "
            f"delete it with `git -C {waybill} branch -D {branch}` "
            "when it holds nothing to keep, then place the order again."
        )
    return ""


def _default_branch(waybill: Path) -> str:
    """
    Return the remote's default branch, from its ``HEAD``.

    Raises RuntimeError when the remote names none.
    """
    out = run(["git", "ls-remote", "--symref", REMOTE, "HEAD"], waybill)
    for line in out.splitlines():
        if line.startswith("ref: refs/heads/") and line.endswith("\tHEAD"):
            return line.removeprefix("ref: refs/heads/").removesuffix("\tHEAD")
    msg = f"the remote {REMOTE} of {waybill} names no default branch: {out!r}"
    raise RuntimeError(msg)


def _repo_of(waybill: Path) -> str:
    """
    Return the waybill's repository as ``owner/repo``, from the remote's URL.

    Raises RuntimeError when the URL does not end in an owner and a repository.
    """
    url = run(["git", "remote", "get-url", REMOTE], waybill).strip()
    match = _REPO.search(url)
    if match is None:
        msg = (
            f"the remote {REMOTE} of {waybill} has the URL {url!r}, with no owner/repo"
        )
        raise RuntimeError(msg)
    return f"{match[1]}/{match[2]}"


def _tickets(fields: Mapping[str, Any]) -> str:
    tickets = list(fields.get("tickets", []))
    if not tickets:
        return "no ticket"
    return ", ".join(tickets)


def _message(name: str, fields: Mapping[str, Any], session_url: str | None) -> str:
    """Return the commit message that places the order ``name``."""
    message = (
        f"chore(orders): place {name}\n\n"
        f"The order's subject is {fields['subject']}, "
        f"and it names {_tickets(fields)}.\n"
    )
    if session_url:
        message += f"\nClaude-Session: {session_url}\n"
    return message


def _body(name: str, fields: Mapping[str, Any], session_url: str | None) -> str:
    """Return the body of the order's pull request."""
    lines = [
        f"Order `{name}` on {fields['subject']}.",
        "",
        f"Tickets: {_tickets(fields)}.",
    ]
    if session_url:
        lines += ["", f"Placed by the session {session_url}"]
    return "\n".join(lines) + "\n"
