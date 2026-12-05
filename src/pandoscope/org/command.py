"""The ``pandoscope org`` commands: parsed arguments in, printed output out."""

from __future__ import annotations

import argparse
import contextlib
import getpass
import secrets as tokens
import shutil
import subprocess
import sys
import tempfile
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pandoscope.org import botnotes, forge, reconcile, releasebot
from pandoscope.org.checks import check_repo
from pandoscope.org.confs import Credentials
from pandoscope.org.init import init_org
from pandoscope.org.orgsync import OrgResult, require_listed, sync_org
from pandoscope.org.plan import Repo, default_plan
from pandoscope.org.planfile import read_agent, read_plan, render_plan
from pandoscope.org.reposync import StepReport, repo_steps
from pandoscope.org.seed import Stamp
from pandoscope.stamp import stamp

# The states of a reconcile or check step that ran, as opposed to one skipped.
RAN = ("OK", "MISSING", "MANUAL", "converged", "incomplete", "DRIFT")


def run_org_init(
    args: argparse.Namespace,
    *,
    run: forge.Run = forge.run,
    exec_: reconcile.Exec = reconcile.run_script,
    stamp_with: Stamp = stamp,
) -> int:
    """
    Run ``org init`` for parsed ``args`` and print what happened.

    Returns 0 when every reconciler converged, 1 when any reported drift
    or a manual step.
    Without ``--board-url`` it finds or creates the org's project board.
    It records the board, found, created or given, in the org variable
    PROJECT_BOARD_URL (``forge.record_board``), where the add-to-project
    workflow reads it.
    The repo plan comes from ``--plan``,
    else from ``--project``, ``--description`` and ``--approver``.
    Raises ValueError when ``--meta`` holds no reconcilers,
    when the release-bot flags come without each other,
    when neither a plan file nor every plan flag is given,
    or for a plan file that lacks a repository of the org's live listing,
    and what any step raises.
    """
    meta = _meta(args)
    release_bot = _release_bot(args)
    # Every check of the arguments runs before _board, which can create a board.
    plan = _plan(args)
    if args.plan:
        require_listed(args.org, plan, Path(args.plan), run)
    board_url = _board(args, run)
    # DECISION:SCOPE — org init records the board itself, with or without a
    # release bot (finding 3 of the fourth sonnet review of #86); with one,
    # the credentials sync declares the same value and finds it set.
    print(forge.record_board(args.org, board_url, run, dry_run=args.dry_run))
    creds = _credentials(release_bot, board_url)
    secrets = _secrets(args, meta, args.org)

    def bound_reconcile(org: str, plan: list[Repo]) -> list[reconcile.Outcome]:
        return reconcile.reconcile(
            org, plan, meta, secrets, creds, dry_run=args.dry_run, exec_=exec_
        )

    with tempfile.TemporaryDirectory(prefix="pandoscope-org-") as scratch:
        workdir = Path(args.workdir or scratch)

        def bound_sync(repo: Repo) -> list[StepReport]:
            return repo_steps(
                args.org,
                repo,
                workdir,
                run=run,
                stamp=stamp_with,
                template_ref=args.template_ref,
                dry_run=args.dry_run,
            )

        result = init_org(
            args.org, plan, sync_repo=bound_sync, reconcile=bound_reconcile
        )
    return _print_org(args.org, result)


def run_org_sync(
    args: argparse.Namespace,
    *,
    run: forge.Run = forge.run,
    exec_: reconcile.Exec = reconcile.run_script,
    stamp_with: Stamp = stamp,
) -> int:
    """
    Run ``org sync`` for parsed ``args`` and print what happened.

    The org file is ``--plan``, by default ``org.yml`` in the meta checkout.
    It is ``org init`` without what only a first setup does:
    it keeps the org's board but creates none,
    and it never seeds the secrets dir.
    Returns 1 when any reconciler reported drift or a manual step,
    or a check reported MISSING, else 0.
    Raises ValueError for an invalid org file, one that names no agent,
    or one that lacks a repository of the org's live listing,
    for a ``--meta`` without reconcilers, or a secrets dir that does not exist,
    all before any forge call; and what any step raises.
    """
    meta = _meta(args)
    release_bot = _release_bot(args)
    path = Path(args.plan) if args.plan else meta / "org.yml"
    plan = read_plan(path, args.org)
    agent = read_agent(path)
    if agent is None:
        msg = f"{path} names no agent; org sync needs agent: <login>"
        raise ValueError(msg)
    secrets = _secrets(args, meta, args.org)
    reconcile.require_seeded(args.org, secrets)
    require_listed(args.org, plan, path, run)
    board_url = args.board_url or _found_board(args.org, run)
    creds = _credentials(release_bot, board_url)

    def bound_reconcile(org: str, plan: list[Repo]) -> list[reconcile.Outcome]:
        return reconcile.reconcile(
            org, plan, meta, secrets, creds, dry_run=args.dry_run, exec_=exec_
        )

    with tempfile.TemporaryDirectory(prefix="pandoscope-org-") as scratch:
        workdir = Path(args.workdir or scratch)

        def bound_sync(repo: Repo) -> list[StepReport]:
            return repo_steps(
                args.org,
                repo,
                workdir,
                run=run,
                stamp=stamp_with,
                template_ref=args.template_ref,
                dry_run=args.dry_run,
            )

        result = sync_org(
            args.org,
            plan,
            sync_repo=bound_sync,
            reconcile=bound_reconcile,
            check=lambda repo: check_repo(args.org, repo, agent, run),
        )
    return _print_org(args.org, result)


def _found_board(org: str, run: forge.Run) -> str | None:
    """Return the org's board as ``forge.find_board`` finds it, and print how."""
    url, event = forge.find_board(org, run)
    if url:
        print(f"board: {event} {url}")
    else:
        print("board: none (org init creates one)")
    return url


def _print_org(org: str, result: OrgResult) -> int:
    """
    Print what an org run did: the per-repo steps, each reconciler, each check.

    Returns 1 when any reconciler reported drift or a manual step,
    a check reported MISSING, or a step FAILED, else 0.
    A repo's FAILED step is printed below the steps it had done.
    """
    for name, reports in result.repos.items():
        done = [report for report in reports if report.state != "FAILED"]
        if done:
            print(f"{org}/{name}: {'; '.join(_step(report) for report in done)}")
        for report in reports:
            if report.state == "FAILED":
                _print_report(f"{org}/{name}", report)
    absent = [
        name
        for name, reports in result.repos.items()
        if any(report.state == "would reconcile" for report in reports)
    ]
    for outcome in result.outcomes:
        verdict = _verdict(outcome)
        if verdict == "converged" and absent:
            # Converged says nothing of a repo the reconcilers could not see.
            verdict += (
                f" on the repos that exist; {', '.join(absent)}"
                " would be reconciled once created"
            )
        print(f"{outcome.name}: {verdict}")
        for line in outcome.lines:
            print(f"  {line}")
    if result.failed is not None:
        print(f"reconcile: {result.failed.state}")
        for line in result.failed.lines:
            print(f"  {line}")
    for name, report in result.checks.items():
        _print_report(f"{org}/{name}", report)
    drift = any(outcome.code == 1 for outcome in result.outcomes)
    missing = any(report.state == "MISSING" for report in result.checks.values())
    steps = [step for reports in result.repos.values() for step in reports]
    steps += result.checks.values()
    failure = result.failed is not None or any(step.state == "FAILED" for step in steps)
    return 1 if drift or missing or failure else 0


def reveal_in_finder(path: Path) -> None:
    """Show ``path`` selected in a Finder window, on macOS; elsewhere do nothing."""
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", str(path)], check=False)  # noqa: S603, S607 - fixed command


def run_org_release_bot(
    args: argparse.Namespace,
    *,
    fetch: releasebot.Fetch = releasebot.fetch,
    browse: Callable[[str], object] = webbrowser.open,
    reveal: Callable[[Path], object] = reveal_in_finder,
    ask: Callable[[str], str] = getpass.getpass,
) -> int:
    """
    Create the org's release bot through the app-manifest flow; return 0.

    Opens the manifest page and, once the app exists, its install page in the
    principal's browser, reads the address GitHub redirected to from the
    terminal, and prints the client ID. The key goes to the org's secrets
    directory and is never printed.
    Raises FileExistsError before anything else when the secrets directory
    already holds a key, and what any step raises.
    """
    _check_shapes(args)
    # DECISION:IFACE — one app per org, named after it by default;
    # --name for an org that already chose another (ada-release-bot).
    name = args.name or releasebot.default_name(args.org)
    if not releasebot.APP_NAME.fullmatch(name):
        msg = (
            f"app name={name!r} is not a name this command takes"
            " (up to 34 letters, digits and single inner hyphens)"
        )
        raise ValueError(msg)
    secrets = _secrets(args, Path(args.meta), args.org)
    key = secrets / releasebot.KEY_FILE
    # DECISION:SEC — the secrets directory is checked and locked before
    # GitHub creates anything, and stays locked until the key is kept: a
    # directory that cannot take the key must not leave an app behind.
    with releasebot.secrets_directory(secrets) as directory:
        if releasebot.key_in_use_at(directory):
            msg = (
                f"{key} already holds the org's release-bot key;"
                " move it away to replace the app"
            )
            raise FileExistsError(msg)
        # Without a reachable API the exchange fails after GitHub created the app.
        releasebot.reach(fetch)
        # Only a public app shows here; GitHub's form is where a private one shows.
        if releasebot.public_app_named(name.lower(), fetch):
            msg = (
                f"app name={name!r} is taken by a public GitHub App;"
                " choose another with --name"
            )
            raise ValueError(msg)
        # DECISION:IFACE — --drag opens no browser: the owner drags the page
        # into the window logged in as an org owner, whichever profile that is.
        show = reveal if args.drag else (lambda page: browse(page.as_uri()))
        conversion = _converted(
            args.org, name, key, fetch=fetch, show=show, drag=args.drag, ask=ask
        )
        checked = refused = False
        try:
            try:
                releasebot.check(conversion, args.org, name)
            except ValueError:
                refused = True
                print(botnotes.refused_note(conversion, args.org, name))
                raise
            checked = True
            record = releasebot.store_at(directory, secrets, conversion, args.org)
            install = releasebot.install_url(record["slug"])
            print(f"Created {record['slug']} (app id {record['app_id']}).")
            print(f"Client ID: {record['client_id']}")
            print(f"Private key: {key}")
            print(f"Install it on {args.org}, all repositories: {install}")
        except BaseException as error:
            # Say what is on disk now, not what the exception suggests.
            if not refused:
                print(
                    _stopped_note(
                        directory,
                        conversion,
                        args.org,
                        key,
                        checked=checked,
                        error=error,
                    )
                )
            raise
    if args.drag:
        print("Copy that link into the same browser window.")
    else:
        browse(install)
    return 0


def _stopped_note(
    directory: int,
    conversion: dict[str, Any],
    org: str,
    key: Path,
    *,
    checked: bool,
    error: BaseException,
) -> str:
    """
    Return the note for a run that stopped after the conversion.

    The note follows from what is on disk.
    """
    if not releasebot.key_in_use_at(directory):
        if not checked:
            return botnotes.unchecked_note(conversion, org)
        recorded = releasebot.record_at(directory)
        return botnotes.lost_key_note(conversion, org, key, recorded=recorded)
    if isinstance(error, FileExistsError):
        return botnotes.lost_key_note(conversion, org, key, key_in_use=True)
    return botnotes.kept_note(conversion, org, key)


def _converted(
    org: str,
    name: str,
    key: Path,
    *,
    fetch: releasebot.Fetch,
    show: Callable[[Path], object],
    drag: bool,
    ask: Callable[[str], str],
) -> dict[str, Any]:
    """
    Send the manifest through the browser and read the pasted redirect.

    Returns GitHub's conversion.
    """
    state = tokens.token_urlsafe(24)
    # DECISION:SEC — GitHub sends the browser back to the org's own apps
    # page and the principal pastes that address: no local port to squat,
    # no local server to flood.
    apps = releasebot.apps_url(org)
    app = releasebot.manifest(org, name, apps)
    sent = False
    try:
        page = releasebot.page_file(releasebot.form_page(org, app, state))
        try:
            if drag:
                print(
                    f"Drag {page} into the browser window"
                    f" logged in as an owner of {org}:"
                )
                print(f"it sends the manifest of {name} to GitHub.")
            else:
                print(f"Opening {page}: it sends the manifest of {name} to GitHub.")
            print(
                f"On GitHub, check that the page creates {name} for {org},"
                ' then confirm "Create GitHub App".'
            )
            print(
                f"GitHub then opens {apps}?code=…&state=…:"
                " paste that address here (it is not shown)."
            )
            print(
                "If the browser lands anywhere else, do not paste:"
                f" delete any new app at {apps} and run again."
            )
            print(
                f"If GitHub says the name {name} is taken, do not change it there:"
                " close the tab, press Ctrl-C and run again with --name <another name>."
            )
            show(page)
            sent = True
            code = _pasted_code(ask, org, state)
        finally:
            # Best effort: a stray file in the directory must not cost the code.
            with contextlib.suppress(OSError):
                page.unlink(missing_ok=True)
            shutil.rmtree(page.parent, ignore_errors=True)
        return releasebot.convert(code, fetch)
    except BaseException:
        if sent:
            # Whether GitHub created the app is unknown here: say where to look.
            print(botnotes.unconverted_note(org, name, key))
        raise


def _pasted_code(
    ask: Callable[[str], str], org: str, state: str, tries: int = 3
) -> str:
    """
    Return the code from the redirect address the principal pastes.

    Asks up to ``tries`` times.
    """
    apps = releasebot.apps_url(org)
    for _ in range(tries):
        code = releasebot.pasted_code(
            ask(f"Paste the address of {apps} as GitHub shows it: "), org, state
        )
        if code is not None:
            return code
        print(
            "That is not the address GitHub redirected this flow to"
            f" ({apps}?code=…&state=…)."
        )
    msg = f"{tries} pasted addresses were not this flow's redirect to {apps}"
    raise ValueError(msg)


def run_org_plan(args: argparse.Namespace) -> int:
    """Print the default repo plan for parsed ``args`` as a plan file; return 0."""
    plan = default_plan(
        args.org,
        project=args.project,
        description=args.description,
        approvers=args.approver,
    )
    print(render_plan(args.org, args.approver, plan), end="")
    return 0


def _plan(args: argparse.Namespace) -> list[Repo]:
    """Return the plan from ``--plan``, else the default plan from the flags."""
    if args.plan:
        return read_plan(Path(args.plan), args.org)
    if not (args.project and args.description and args.approver):
        msg = (
            "give --plan, or --project, --description and --approver;"
            f" got project={args.project!r} description={args.description!r}"
            f" approver={args.approver!r}"
        )
        raise ValueError(msg)
    return default_plan(
        args.org,
        project=args.project,
        description=args.description,
        approvers=args.approver,
    )


def _check_shapes(args: argparse.Namespace) -> None:
    """
    Refuse values that would leave their place in a path, URL or the sourced conf.

    Raises ValueError naming the argument.
    """
    if not releasebot.LOGIN.fullmatch(args.org):
        msg = f"org={args.org!r} is not a GitHub org name"
        raise ValueError(msg)
    checks = [
        ("release_bot_app", "--release-bot-app", releasebot.SLUG),
        ("release_bot_client_id", "--release-bot-client-id", releasebot.CLIENT_ID),
        ("board_url", "--board-url", releasebot.BOARD_URL),
    ]
    for attr, flag, shape in checks:
        value = getattr(args, attr, None)
        if value is not None and not shape.fullmatch(value):
            msg = f"{flag}={value!r} does not have the shape GitHub gives it"
            raise ValueError(msg)


def _meta(args: argparse.Namespace) -> Path:
    """Return ``--meta``; raises ValueError when it holds no reconcilers."""
    meta = Path(args.meta)
    if not (meta / "scripts" / "sync-gh-repo-settings.sh").exists():
        msg = f"--meta {meta} has no scripts/sync-gh-repo-settings.sh"
        raise ValueError(msg)
    return meta


def _secrets(args: argparse.Namespace, meta: Path, owner: str) -> Path:
    """Return ``--secrets``, by default the owner's dir in the meta checkout."""
    return Path(args.secrets) if args.secrets else meta / ".secrets" / "orgs" / owner


def _credentials(
    release_bot: tuple[str, str] | None, board_url: str | None
) -> Credentials | None:
    """Return the credential facts, or None without a release-bot app."""
    if release_bot is None:
        return None
    app, client_id = release_bot
    return Credentials(app_slug=app, client_id=client_id, board_url=board_url)


def _release_bot(args: argparse.Namespace) -> tuple[str, str] | None:
    app, client_id = args.release_bot_app, args.release_bot_client_id
    if bool(app) != bool(client_id):
        msg = "--release-bot-app and --release-bot-client-id go together"
        raise ValueError(msg)
    if not app:
        return None
    return app, client_id


def _board(args: argparse.Namespace, run: forge.Run) -> str | None:
    """
    Return the board URL the principal passed, else the org's own board's.

    Prints a ``board:`` line for each outcome, a given board's too
    (finding 6 of the fourth sonnet review of #86).
    """
    if args.board_url:
        print(f"board: given {args.board_url}")
        return str(args.board_url)
    url, event = forge.ensure_board(args.org, run, dry_run=args.dry_run)
    if url:
        print(f"board: {event} {url}")
    else:
        print(f"board: {event}")
    return url


def _print_report(full: str, report: StepReport) -> None:
    """
    Print one step of ``full``'s repo, on one line or with its lines below.

    Below go the lines of a reconcile or check that ran, of a FAILED step,
    and of any step with more than one line.
    """
    ran = report.step in ("reconcile", "check") and report.state in RAN
    if ran or report.state == "FAILED" or len(report.lines) > 1:
        print(f"{full}: {report.step} {report.state}")
        for line in report.lines:
            print(f"  {line}")
    else:
        print(f"{full}: {_step(report)}")


def _step(report: StepReport) -> str:
    detail = f" ({', '.join(report.lines)})" if report.lines else ""
    return f"{report.step} {report.state}{detail}"


def _verdict(outcome: reconcile.Outcome) -> str:
    if outcome.code is None:
        return "skipped"
    if outcome.code == 0:
        return "converged"
    return f"exit {outcome.code}"
