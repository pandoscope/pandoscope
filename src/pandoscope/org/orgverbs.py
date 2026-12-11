"""
``init org``, ``status org`` and ``apply org`` on the command line.

Parsed arguments in, the exit code back.

Exit codes as ``records`` names them; a refusal raises ValueError (exit 2)
and a forge call that fails raises RuntimeError worded as one line (exit 3).
"""

from __future__ import annotations

import argparse
import getpass
import sys
import tempfile
import webbrowser
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from pandoscope.org import forge, releasebot
from pandoscope.org.account import (
    APPLY_SCOPES,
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
from pandoscope.org.bootstrap import bootstrapped_from, clone_instead, holds_config
from pandoscope.org.botflow import create_release_bot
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
from pandoscope.org.orgapply import apply_org
from pandoscope.org.orgpatch import add_patch
from pandoscope.org.orgrun import CreateBot, Stage, Tools
from pandoscope.org.orgsection import FORGE_PLANS, PROTECTIONS
from pandoscope.org.orgstatus import NoOrgFile, OrgConfig, read_config, status_org
from pandoscope.org.planfile import LOGIN
from pandoscope.org.quietstamp import quiet_stamp
from pandoscope.org.records import Record, render_json
from pandoscope.org.seed import Stamp
from pandoscope.org.signer import AGENT_GITCONFIG
from pandoscope.org.verbs import print_records, terminal_ask, terminal_confirm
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
    parser.add_argument(
        "--agent-signing-key",
        default=None,
        metavar="PATH",
        help="the agent's public SSH signing key, which DIR/.secrets/agent.gitconfig"
        " names for the stamps' and config commits' signatures",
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


def add_apply_org_parser(
    apply_sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``apply org``: bring a whole org to its org file on the forge."""
    parser = apply_sub.add_parser(
        "org",
        help="bring a whole org to its org file on the forge: the org-level part,"
        " then every repository; the only org command that writes to live",
    )
    parser.add_argument(
        "--meta",
        required=True,
        help="the org's config: a clone of its config repository on the branch of"
        " a config pull request, or init's directory for the bootstrap",
    )
    parser.add_argument("--json", action="store_true", help="one JSON record per line")
    parser.add_argument(
        "--workdir", default=None, help="scratch space (default: a temporary directory)"
    )
    chosen = parser.add_mutually_exclusive_group()
    chosen.add_argument(
        "--patch",
        dest="mode",
        action="store_const",
        const="patch",
        default=None,
        help="write the planned snapshots, choose their parts with git add -p,"
        " and apply only what is staged",
    )
    chosen.add_argument(
        "--staged",
        dest="mode",
        action="store_const",
        const="staged",
        help="apply only the part of the planned snapshots staged by other means",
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
    ask: Ask | None = None,
    confirm: Confirm | None = None,
    as_token: TokenRun = token_run,
) -> int:
    """
    Run the ``init org`` wizard for parsed ``args``; print its screen.

    ``ask`` None asks each question at this terminal (``terminal_ask``).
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
        signing_key=args.agent_signing_key,
    )
    confirm = confirm or terminal_confirm(
        f"Write {meta / ORG_FILE} and lay out its secrets directory? Type yes: "
    )
    ask = ask or terminal_ask() or input
    if confirm is None:
        lacking = unanswered(given, meta)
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
        draft = draft_org(
            org, given, run=account.run, ask=ask, plan_read=plan_read, meta=meta
        )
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
    if draft.signing_key is not None:
        config = meta / AGENT_GITCONFIG
        print(f"wrote {config}: {draft.agent} signs with {draft.signing_key}")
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
    ask = ask or terminal_ask()
    config = _read_config(args, run, git, ask, as_token)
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
                workdir=Path(args.workdir or scratch),
            )
        except RuntimeError as error:
            remedy = f"act as an owner of {config.org} with a token that may read it"
            raise RuntimeError(one_line(error, remedy)) from None
    _show(config.org, report.head, as_json=args.json, grade=report.grade)
    print_records(report.records, as_json=args.json)
    return report.code


def run_apply_org(
    args: argparse.Namespace,
    *,
    run: forge.Run = forge.run,
    git: forge.Run = forge.run,
    stamp_with: Stamp = quiet_stamp,
    ask: Ask | None = None,
    as_token: TokenRun = token_run,
    create_bot: CreateBot | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    stage: Stage | None = None,
) -> int:
    """
    Run ``apply org`` for parsed ``args``; print each phase as it is ready.

    ``stage`` runs ``git add -p`` for ``--patch``; None runs it at this terminal.

    ``ask`` None asks at this terminal when there is one (``terminal_ask``),
    the account too; without one, a plan with a change stops before any write.
    ``create_bot`` None runs the release bot's app-manifest flow in the browser
    (``botflow.create_release_bot``).
    Returns the exit code ``orgapply.apply_org`` returns.
    Raises ValueError for refused input and RuntimeError, as one line,
    for a forge call that fails before the writes.
    """
    ask = ask or terminal_ask()
    config = _read_config(args, run, git, ask, as_token)
    account = _account(args, run, ask, as_token)
    _show(config.org, first_line(account, config.agent), as_json=args.json)
    require_owner(config.org, account, "apply org")
    require_scopes(account, APPLY_SCOPES, "apply org")
    show = _printer(config.org, as_json=args.json)
    with tempfile.TemporaryDirectory(prefix="pandoscope-apply-org-") as scratch:
        tools = Tools(
            git=git,
            stamp=stamp_with,
            workdir=Path(args.workdir or scratch),
            now=now,
            show=show,
            ask=ask,
            create_bot=create_bot or _browser_bot,
            stage=stage or add_patch,
        )
        try:
            return apply_org(config, account, tools, args.mode)
        except RuntimeError as error:
            remedy = f"act as an owner of {config.org} with a token that may write it"
            raise RuntimeError(one_line(error, remedy)) from None


def _read_config(
    args: argparse.Namespace,
    run: forge.Run,
    git: forge.Run,
    ask: Ask | None,
    as_token: TokenRun,
) -> OrgConfig:
    """
    Return the config in ``--meta``, refusing a directory without ``org.yml``.

    Where that directory is no git checkout but the clone the bootstrap's last
    line names (``bootstrap.bootstrapped_from``), and the org's ``meta`` on the
    forge holds ``org.yml``, the refusal says to clone it, not to run
    ``init org`` (the third real run of #96).
    Raises ValueError, and what the forge's read raises.
    """
    meta = Path(args.meta)
    try:
        return read_config(meta, git)
    except NoOrgFile:
        found = None if _is_checkout(meta, git) else bootstrapped_from(meta)
        if found is None:
            raise
        org, source = found
        account = _account(args, run, ask, as_token)
        if not holds_config(org, account.run):
            raise
        raise ValueError(clone_instead(meta, org, source, account.login)) from None


def _is_checkout(meta: Path, git: forge.Run) -> bool:
    """Whether ``meta`` is a git checkout with a commit."""
    try:
        git(["git", "-C", str(meta), "rev-parse", "--verify", "HEAD"], None)
    except (RuntimeError, OSError):
        return False
    return True


def _browser_bot(org: str, name: str, secrets: Path) -> dict[str, object]:
    """The release bot's flow in the owner's browser, the address pasted unshown."""
    return create_release_bot(
        org,
        name,
        secrets,
        fetch=releasebot.fetch,
        browse=webbrowser.open,
        ask=_paste,
    )


def _paste(prompt: str) -> str:
    """
    Ask for the pasted address, unshown, once the steps above it are on the screen.

    ``getpass`` writes its prompt to the terminal itself; stdout, piped through
    ``tee``, still holds the steps unless flushed first.
    """
    sys.stdout.flush()
    return getpass.getpass(prompt)


def _printer(org: str, *, as_json: bool) -> Callable[[str, list[Record]], None]:
    """Print a phase: its first line alone, or a heading line and its records."""

    def show(head: str, records: list[Record]) -> None:
        if not records:
            _show(org, head, as_json=as_json)
            return
        if not as_json:
            print(f"{head}:")
        print_records(records, as_json=as_json)

    return show


def _account(
    args: argparse.Namespace, run: forge.Run, ask: Ask | None, as_token: TokenRun
) -> Acting:
    return acting(args.as_login, run=run, ask=ask, as_token=as_token)


def _show(org: str, line: str, *, as_json: bool, grade: str = "verified") -> None:
    """Print a first line: as text, or as a record of its own under ``--json``."""
    print(render_json(Record(org, "INFO", line, grade=grade)) if as_json else line)
