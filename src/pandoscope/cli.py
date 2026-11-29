"""Command-line interface."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import yaml

from pandoscope import __version__
from pandoscope.org.command import (
    run_org_init,
    run_org_plan,
    run_org_sync,
    run_repo_sync,
)
from pandoscope.reinset.compose import Composition, compose
from pandoscope.reinset.order import validate_order
from pandoscope.stamp import TEMPLATE_REF, TEMPLATE_URL, parse_data, stamp


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser."""
    parser = argparse.ArgumentParser(
        prog="pandoscope",
        description=(
            "Agentic engineering instrument: high-level commands to run a "
            "Pandoscope-powered project as a self-improving software factory."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"pandoscope {__version__}"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    stamp_parser = subparsers.add_parser(
        "stamp", help=f"render the project scaffold ({TEMPLATE_URL})"
    )
    stamp_parser.add_argument(
        "directory", nargs="?", default=".", help="target directory (default: .)"
    )
    stamp_parser.add_argument(
        "-d",
        "--data",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="answer a template question (repeatable)",
    )
    stamp_parser.add_argument(
        "--defaults",
        action="store_true",
        help="use template defaults for unanswered questions",
    )
    stamp_parser.add_argument(
        "--vcs-ref", default=None, help="template branch, tag, or commit"
    )
    compose_parser = subparsers.add_parser(
        "compose",
        help="compose the session reinset from a SessionStart hook (skills#179)",
    )
    compose_parser.add_argument(
        "--session-root",
        default=None,
        help="directory holding the session's clones (default: $SESSION_ROOT, else .)",
    )
    order_parser = subparsers.add_parser(
        "order", help="waybill orders (pandoscope/waybill#1)"
    )
    order_sub = order_parser.add_subparsers(dest="order_command", required=True)
    check_parser = order_sub.add_parser(
        "check", help="validate order files against the order schema"
    )
    check_parser.add_argument("files", nargs="+", help="orders/<name>.yml files")
    add_org_parser(subparsers)
    add_repo_parser(subparsers)
    return parser


def add_repo_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``repo sync``: bring one repository to its repo-mode file."""
    repo_parser = subparsers.add_parser("repo", help="one repository and its settings")
    repo_sub = repo_parser.add_subparsers(dest="repo_command", required=True)
    sync_parser = repo_sub.add_parser(
        "sync",
        help="create the repo, stamp its first commit, reconcile it, check it",
    )
    sync_parser.add_argument("file", help="the repo-mode file (pandoscope.yml)")
    sync_parser.add_argument(
        "--dry-run", action="store_true", help="report every change and make none"
    )
    sync_parser.add_argument(
        "--workdir",
        default=None,
        help="where to prepare the stamp (default: a temporary directory)",
    )
    sync_parser.add_argument(
        "--template-ref",
        default=TEMPLATE_REF,
        help="the template ref to stamp at: a tag, branch or commit "
        f"(default: {TEMPLATE_REF})",
    )
    sync_parser.add_argument(
        "--meta",
        default=None,
        help="checkout of a meta repo carrying scripts/sync-gh-*.sh; "
        "without it, the reconcile step is skipped",
    )
    add_reconcile_options(
        sync_parser,
        board_help="the org's project board, for the credentials (default: none)",
    )


def add_reconcile_options(parser: argparse.ArgumentParser, *, board_help: str) -> None:
    """Add the options the reconcile step reads besides ``--meta``."""
    parser.add_argument(
        "--secrets",
        default=None,
        help="the org's secret material and reconciler state "
        "(default: <meta>/.secrets/orgs/<org>)",
    )
    parser.add_argument(
        "--release-bot-app",
        default=None,
        help="slug of the org's release-bot GitHub App; without it, "
        "credentials are skipped",
    )
    parser.add_argument(
        "--release-bot-client-id", default=None, help="client ID of that app"
    )
    parser.add_argument("--board-url", default=None, help=board_help)


def add_org_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``org init``: create an org's repos, stamp them, reconcile the org."""
    org_parser = subparsers.add_parser("org", help="an org's repos and settings")
    org_sub = org_parser.add_subparsers(dest="org_command", required=True)
    init_parser = org_sub.add_parser(
        "init",
        help="create the org's repos, stamp them, seed them with meta's reconcilers",
    )
    init_parser.add_argument("org", help="the GitHub organization")
    init_parser.add_argument(
        "--project",
        default=None,
        help="name of the project's code repo (without --plan)",
    )
    init_parser.add_argument(
        "--description",
        default=None,
        help="purpose of the project's code repo (without --plan)",
    )
    init_parser.add_argument(
        "--approver",
        action="append",
        default=None,
        help="human login whose Approve satisfies the merge gate "
        "(repeatable; without --plan)",
    )
    init_parser.add_argument(
        "--meta",
        required=True,
        help="checkout of a meta repo carrying scripts/sync-gh-*.sh",
    )
    add_reconcile_options(
        init_parser,
        board_help="use this board instead of the org's own (found or created)",
    )
    init_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="create and stamp nothing; run every reconciler with --dry-run",
    )
    init_parser.add_argument(
        "--workdir",
        default=None,
        help="where to clone the repos for stamping (default: a temporary directory)",
    )
    init_parser.add_argument(
        "--plan",
        default=None,
        help="the org's repo plan file (org.yml in its meta repo)",
    )
    init_parser.add_argument(
        "--template-ref",
        default=TEMPLATE_REF,
        help="the template ref to stamp at: a tag, branch or commit "
        f"(default: {TEMPLATE_REF})",
    )
    add_org_sync_parser(org_sub)
    plan_parser = org_sub.add_parser(
        "plan",
        help="print the default repo plan as a file to edit and pass to --plan",
    )
    plan_parser.add_argument("org", help="the GitHub organization")
    plan_parser.add_argument(
        "--project", required=True, help="name of the project's code repo"
    )
    plan_parser.add_argument(
        "--description", required=True, help="purpose of the project's code repo"
    )
    plan_parser.add_argument(
        "--approver",
        action="append",
        required=True,
        help="human login whose Approve satisfies the merge gate (repeatable)",
    )


def add_org_sync_parser(
    org_sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``org sync``: repo sync for every entry of the org file, then the org."""
    sync_parser = org_sub.add_parser(
        "sync",
        help="repo sync for every entry of the org file, "
        "reconcile the org, check every repo",
    )
    sync_parser.add_argument("org", help="the GitHub organization")
    sync_parser.add_argument(
        "--meta",
        required=True,
        help="checkout of a meta repo carrying scripts/sync-gh-*.sh",
    )
    sync_parser.add_argument(
        "--plan",
        default=None,
        help="the org file (default: <meta>/org.yml)",
    )
    add_reconcile_options(
        sync_parser,
        board_help="use this board instead of the org's recorded one",
    )
    sync_parser.add_argument(
        "--dry-run", action="store_true", help="report every change and make none"
    )
    sync_parser.add_argument(
        "--workdir",
        default=None,
        help="where to prepare the stamps (default: a temporary directory)",
    )
    sync_parser.add_argument(
        "--template-ref",
        default=TEMPLATE_REF,
        help="the template ref to stamp new repos at: a tag, branch or commit "
        f"(default: {TEMPLATE_REF})",
    )


def main(argv: list[str] | None = None) -> int:
    """Run the CLI."""
    args = build_parser().parse_args(argv)
    if args.command == "stamp":
        try:
            data = parse_data(args.data)
        except ValueError as error:
            build_parser().error(str(error))
        stamp(
            args.directory,
            data,
            defaults=args.defaults,
            vcs_ref=args.vcs_ref,
        )
    if args.command == "compose":
        print(run_compose(args.session_root).render_text, end="")
    if args.command == "order":
        return run_order_check(args.files)
    if args.command in ("repo", "org"):
        try:
            return run_org_or_repo(args)
        except ValueError as error:
            # A refusal names what is wrong; a traceback would bury it (#71).
            print(f"error: {error}", file=sys.stderr)
            return 2
    return 0


def run_org_or_repo(args: argparse.Namespace) -> int:
    """
    Run the ``repo`` or ``org`` command ``args`` names; return its exit code.

    Raises ValueError for a refusal, and what the command raises.
    """
    if args.command == "repo":
        return run_repo_sync(args)
    if args.command == "org" and args.org_command == "plan":
        return run_org_plan(args)
    if args.command == "org" and args.org_command == "sync":
        return run_org_sync(args)
    if args.command == "org" and not args.plan:
        missing = [
            flag
            for flag, value in (
                ("--project", args.project),
                ("--description", args.description),
                ("--approver", args.approver),
            )
            if not value
        ]
        if missing:
            build_parser().error(f"without --plan, org init needs {', '.join(missing)}")
    return run_org_init(args)


def run_order_check(files: list[str]) -> int:
    """Validate each order file. Print every violation. Return 1 when any file fails."""
    failed = 0
    for name in files:
        path = Path(name)
        try:
            data = yaml.safe_load(path.read_text())
        except (OSError, yaml.YAMLError) as error:
            print(f"{path}: cannot read as YAML: {error}")
            failed += 1
            continue
        violations = validate_order(data, path.stem)
        if violations:
            failed += 1
            for violation in violations:
                print(f"{path}: {violation}")
        else:
            print(f"{path}: ok")
    return 1 if failed else 0


def run_compose(session_root: str | None) -> Composition:
    """
    Compose from the process environment.

    ``session_root`` falls back to ``$SESSION_ROOT``, then the working
    directory. Returns the composition. Raises what the composer raises.
    """
    root = Path(session_root or os.environ.get("SESSION_ROOT") or ".").resolve()
    path_dirs = [Path(entry) for entry in os.environ.get("PATH", "").split(os.pathsep)]
    return compose(os.environ, root, Path.home(), path_dirs)
