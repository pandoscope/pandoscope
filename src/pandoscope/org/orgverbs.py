"""
``init org`` and ``status org`` on the command line.

Parsed arguments in, the exit code back.

Exit codes as ``records`` names them; a refusal raises ValueError (exit 2)
and a forge call that fails raises RuntimeError worded as one line (exit 3).
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from pandoscope.org import forge, reconcile
from pandoscope.org.account import (
    INIT_SCOPES,
    STATUS_SCOPES,
    Acting,
    Ask,
    TokenRun,
    acting,
    first_line,
    one_line,
    require_owner,
    require_scopes,
    token_run,
)
from pandoscope.org.apply import Confirm
from pandoscope.org.initorg import (
    OrgGiven,
    check_draft,
    check_meta,
    draft_org,
    forge_plan_of,
    screen,
    unanswered,
    write_org,
)
from pandoscope.org.member import ORG_FILE
from pandoscope.org.orgsection import FORGE_PLANS, PROTECTIONS
from pandoscope.org.orgstatus import read_config, status_org
from pandoscope.org.planfile import LOGIN
from pandoscope.org.records import Record, render_json
from pandoscope.org.verbs import print_records, terminal_confirm
from pandoscope.org.wizard import no_terminal


def add_init_org_parser(
    init_sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``init org``: the first org file of an org, in a new directory."""
    parser = init_sub.add_parser(
        "org",
        help="write the first org file of an org that exists into a new directory,"
        " and lay out its secrets directory; changes nothing on the forge",
    )
    parser.add_argument("org", help="the GitHub organization; it must exist")
    parser.add_argument(
        "--meta", required=True, help="a new directory for the org's config"
    )
    parser.add_argument("--project", default=None, help="the code repository's name")
    parser.add_argument("--description", default=None, help="its purpose")
    parser.add_argument(
        "--approver",
        action="append",
        default=[],
        help="human login whose Approve satisfies the merge gate (repeatable)",
    )
    parser.add_argument(
        "--agent", default=None, help="the login the org's agent sessions act as"
    )
    parser.add_argument(
        "--forge-plan", default=None, choices=FORGE_PLANS, help="the org's plan"
    )
    parser.add_argument(
        "--protection",
        default=None,
        choices=PROTECTIONS,
        help="how main is protected: rulesets, the merge-bot workflow, or none",
    )
    parser.add_argument(
        "--release-bot",
        default=None,
        help="the release bot's wanted app name (default: <org>-release-bot)",
    )
    parser.add_argument(
        "--board-url", default=None, help="the org's board, when it has one"
    )
    add_as(parser)


def add_status_org_parser(
    status_sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``status org``: how a whole org stands; changes nothing."""
    parser = status_sub.add_parser(
        "org", help="how a whole org stands against its org file; changes nothing"
    )
    parser.add_argument(
        "--meta",
        required=True,
        help="the org's config: a checkout, or init's directory",
    )
    parser.add_argument("--json", action="store_true", help="one JSON record per line")
    parser.add_argument(
        "--workdir", default=None, help="scratch space (default: a temporary directory)"
    )
    add_as(parser)


def add_as(parser: argparse.ArgumentParser) -> None:
    """Add ``--as LOGIN``: which of gh's accounts the run acts as."""
    parser.add_argument(
        "--as",
        dest="as_login",
        default=None,
        metavar="LOGIN",
        help="the gh account to act as; asked at a terminal when gh holds several",
    )


def run_init_org(
    args: argparse.Namespace,
    *,
    run: forge.Run = forge.run,
    ask: Ask = input,
    confirm: Confirm | None = None,
    as_token: TokenRun = token_run,
) -> int:
    """
    Run the ``init org`` wizard for parsed ``args``; print its screen.

    Without a terminal it asks nothing: a run that lacks a flag ends with a
    ``not written`` line naming each such flag, and returns 2.
    The screen is shown before anything is written; ``confirm`` asks for one
    confirmation of it (None: at this terminal, when there is one).
    Returns 0 when the org file was written, 1 when it was not, 2 as above.
    Raises ValueError for refused input, before anything is written,
    and RuntimeError, as one line, for a forge call that fails.
    """
    org, meta = args.org, Path(args.meta)
    if not LOGIN.fullmatch(org):
        msg = f"org={org!r} is not a GitHub org name"
        raise ValueError(msg)
    check_meta(meta)
    given = OrgGiven(
        project=args.project,
        description=args.description,
        approvers=list(args.approver),
        agent=args.agent,
        forge_plan=args.forge_plan,
        protection=args.protection,
        bot_name=args.release_bot,
        board_url=args.board_url,
    )
    confirm = confirm or terminal_confirm(
        f"Write {meta / ORG_FILE} and lay out its secrets directory? Type yes: "
    )
    if confirm is None:
        lacking = unanswered(given)
        if lacking:
            print(
                "not written: without a terminal init asks nothing, and this run"
                f" lacks {', '.join(lacking)}: give them, or run init at a terminal"
            )
            return 2
        ask = no_terminal
    account = _account(args, run, None if ask is no_terminal else ask, as_token)
    print(first_line(account, given.agent))
    require_owner(org, account, "init org")
    require_scopes(account, INIT_SCOPES, "init org")
    try:
        plan_read = forge_plan_of(org, account.run)
        draft = draft_org(org, given, run=account.run, ask=ask, plan_read=plan_read)
    except RuntimeError as error:
        raise RuntimeError(one_line(error, f"act as an owner of {org}")) from None
    with tempfile.TemporaryDirectory(prefix="pandoscope-init-org-") as scratch:
        check_draft(draft, Path(scratch))
    for line in screen(meta, draft):
        print(line)
    if confirm is None:
        print(
            "not written: init writes the org file only after one confirmation"
            " of this screen at a terminal; run it there"
        )
        return 1
    if not confirm():
        print(f"not written: {meta} is unchanged")
        return 1
    files = write_org(meta, draft)
    print(f"wrote {meta / ORG_FILE}")
    print(f"laid out {len(files)} empty secret files; fill each before apply:")
    for path, purpose in files:
        print(f"  {path}: {purpose}")
    print(f"next: pandoscope status org --meta {meta}")
    return 0


def run_status_org(
    args: argparse.Namespace,
    *,
    run: forge.Run = forge.run,
    git: forge.Run = forge.run,
    exec_: reconcile.Exec = reconcile.run_script,
    ask: Ask | None = None,
    as_token: TokenRun = token_run,
) -> int:
    """
    Run ``status org`` for parsed ``args``; print its first lines and records.

    ``ask`` None asks for the account at this terminal when there is one.
    Returns the report's exit code.
    Raises ValueError for refused input and RuntimeError, as one line,
    for a forge call that fails.
    """
    meta = Path(args.meta)
    config = read_config(meta, git)
    if ask is None and sys.stdin.isatty() and sys.stdout.isatty():
        ask = input
    account = _account(args, run, ask, as_token)
    _show(config.org, first_line(account, config.agent), as_json=args.json)
    require_owner(config.org, account, "status org")
    require_scopes(account, STATUS_SCOPES, "status org")
    with tempfile.TemporaryDirectory(prefix="pandoscope-status-org-") as scratch:
        try:
            report = status_org(
                config,
                account,
                git=git,
                exec_=exec_,
                workdir=Path(args.workdir or scratch),
            )
        except RuntimeError as error:
            remedy = f"act as an owner of {config.org} with a token that may read it"
            raise RuntimeError(one_line(error, remedy)) from None
    _show(config.org, report.head, as_json=args.json, grade=report.grade)
    print_records(report.records, as_json=args.json)
    return report.code


def _account(
    args: argparse.Namespace, run: forge.Run, ask: Ask | None, as_token: TokenRun
) -> Acting:
    return acting(args.as_login, run=run, ask=ask, as_token=as_token)


def _show(org: str, line: str, *, as_json: bool, grade: str = "verified") -> None:
    """Print a first line: as text, or as a record of its own under ``--json``."""
    print(render_json(Record(org, "INFO", line, grade=grade)) if as_json else line)
