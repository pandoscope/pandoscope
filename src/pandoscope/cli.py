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
    run_org_release_bot,
    run_org_sync,
)
from pandoscope.org.orgverbs import (
    add_init_org_parser,
    add_status_org_parser,
    run_init_org,
    run_status_org,
)
from pandoscope.org.verbs import (
    add_snapshot_parser,
    run_apply_repo,
    run_init_repo,
    run_status_repo,
    run_status_snapshot,
)
from pandoscope.reinset.compose import Composition, compose, declare
from pandoscope.reinset.order import (
    ShortcodeError,
    find_shortcodes,
    guard_one_map,
    load_shortcodes,
    validate_order,
)
from pandoscope.reinset.role import RoleRefused
from pandoscope.stamp import TEMPLATE_REF, TEMPLATE_URL, parse_data, stamp

# `pandoscope compose --declare` exits with this code when the role line
# sets nothing. meta's prompt hook reads it (environment/hooks/role-gate-prompt.sh).
DECLARATION_REFUSED = 3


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
    compose_parser.add_argument(
        "--declare",
        default=None,
        metavar="ROLE",
        help=(
            "compose ROLE for a role line in a prompt (meta#194); "
            f"exit {DECLARATION_REFUSED} and print the reason "
            "when the line sets nothing"
        ),
    )
    order_parser = subparsers.add_parser(
        "order", help="waybill orders (pandoscope/waybill#1)"
    )
    order_sub = order_parser.add_subparsers(dest="order_command", required=True)
    check_parser = order_sub.add_parser(
        "check", help="validate order files against the order schema"
    )
    check_parser.add_argument("files", nargs="+", help="orders/<name>.yml files")
    result_parser = subparsers.add_parser(
        "result", help="the results of waybill orders (pandoscope#120)"
    )
    result_sub = result_parser.add_subparsers(dest="result_command", required=True)
    result_check = result_sub.add_parser(
        "check", help="validate result files against the result schema"
    )
    result_check.add_argument("files", nargs="+", help="results/<name>.json files")
    shortcodes_parser = subparsers.add_parser(
        "shortcodes", help="the waybill's shortcode map (pandoscope#59)"
    )
    shortcodes_sub = shortcodes_parser.add_subparsers(
        dest="shortcodes_command", required=True
    )
    shortcodes_check = shortcodes_sub.add_parser(
        "check", help="check a shortcodes.json alone, without an order"
    )
    shortcodes_check.add_argument("file", help="the waybill's shortcodes.json")
    add_org_parser(subparsers)
    add_verb_parsers(subparsers)
    return parser


def add_verb_parsers(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``init``, ``status`` and ``apply``, each for a ``repo`` (#77)."""
    init = subparsers.add_parser("init", help="write config for something new")
    init_sub = init.add_subparsers(dest="kind", required=True)
    init_repo = init_sub.add_parser(
        "repo",
        help="a wizard for a new member repository: writes its entry into the"
        " org file of --meta, shows what it would get, changes nothing on the forge",
    )
    init_repo.add_argument(
        "--meta", required=True, help="checkout of the org's config repository"
    )
    init_repo.add_argument("--name", default=None, help="the repository's name")
    init_repo.add_argument("--kind", default=None, help="code, docs, store or plain")
    init_repo.add_argument(
        "--store", default=None, help="the store subtemplate, for kind store"
    )
    init_repo.add_argument("--purpose", default=None, help="its description")
    visibility = init_repo.add_mutually_exclusive_group()
    visibility.add_argument(
        "--private", dest="private", action="store_true", default=None
    )
    visibility.add_argument("--public", dest="private", action="store_false")
    init_repo.add_argument(
        "--agent", default=None, help="the login the org's agent sessions act as"
    )
    init_repo.add_argument(
        "--approver",
        action="append",
        default=[],
        help="human login whose Approve satisfies the merge gate (repeatable)",
    )
    init_repo.add_argument(
        "--template-ref",
        default=None,
        help="the template ref the entry names, which apply stamps at:"
        f" a tag, branch or commit (default: {TEMPLATE_REF})",
    )
    add_init_org_parser(init_sub)
    for verb, help_text in (
        ("status", "how a member repository stands; changes nothing"),
        ("apply", "bring a member repository to its config on the forge"),
    ):
        parser = subparsers.add_parser(verb, help=help_text)
        verb_sub = parser.add_subparsers(dest="kind", required=True)
        repo = verb_sub.add_parser("repo", help=help_text)
        repo.add_argument("target", help="the repository's name in the org file")
        repo.add_argument(
            "--meta", default=None, help="checkout of the org's config repository"
        )
        repo.add_argument(
            "--json", action="store_true", help="one JSON record per line"
        )
        repo.add_argument(
            "--workdir",
            default=None,
            help="where to prepare a stamp (default: a temporary directory)",
        )
        add_reconcile_options(
            repo, board_help="refused: the org's own settings files name the board"
        )
        if verb == "status":
            add_snapshot_parser(verb_sub)
            add_status_org_parser(verb_sub)
        if verb == "apply":
            repo.add_argument(
                "--force",
                action="store_true",
                help="the principal's override: write although a check on the config"
                " pull request's head is not green; names each check it overrode",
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
    add_org_release_bot_parser(org_sub)


def add_org_release_bot_parser(
    org_sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``org release-bot``: create the org's release-bot GitHub App."""
    bot_parser = org_sub.add_parser(
        "release-bot",
        help="create the org's release-bot GitHub App and keep its key for org init",
    )
    bot_parser.add_argument("org", help="the GitHub organization")
    bot_parser.add_argument(
        "--meta",
        required=True,
        help="checkout of the meta repo whose secrets directory receives the key",
    )
    bot_parser.add_argument(
        "--name", default=None, help="the app's name (default: <org>-release-bot)"
    )
    bot_parser.add_argument(
        "--secrets",
        default=None,
        help="where the key and record go (default: <meta>/.secrets/orgs/<org>)",
    )
    bot_parser.add_argument(
        "--drag",
        action="store_true",
        help="open no browser: show the manifest page in Finder to drag into the"
        " browser window logged in as an org owner, and print the install link",
    )


def add_org_sync_parser(
    org_sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``org sync``: the per-repo steps for every entry, then the org."""
    sync_parser = org_sub.add_parser(
        "sync",
        help="create and stamp every repo the org file lists, "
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
        if args.declare is None:
            print(run_compose(args.session_root).render_text, end="")
            return 0
        try:
            composition = run_declare(args.declare, args.session_root)
        except RoleRefused as refusal:
            print(f"ROLE LINE REFUSED: {refusal}")
            return DECLARATION_REFUSED
        print(composition.render_text, end="")
    if args.command == "order":
        return run_order_check(args.files)
    if args.command == "result":
        return run_result_check(args.files)
    if args.command in ("init", "status", "apply"):
        try:
            return run_verb(args)
        except ValueError as error:
            print(f"error: {error}", file=sys.stderr)
            return 2
        except RuntimeError as error:
            # Point 3 of #97: a forge call failed where nothing handles it,
            # so the run could not check or finish (ruling 6 of #75: exit 3).
            print(f"error: {error}", file=sys.stderr)
            return 3
    if args.command == "org":
        try:
            return run_org(args)
        except ValueError as error:
            # A refusal names what is wrong; a traceback would bury it (#71).
            print(f"error: {error}", file=sys.stderr)
            return 2
    if args.command == "shortcodes":
        return run_shortcodes_check(args.file)
    return 0


def run_shortcodes_check(file: str) -> int:
    """
    Check the waybill's shortcode map alone. Print what fails. Return 1 when it fails.

    ``file`` is the map under any name: ``<waybill>/shortcodes.json``,
    or a candidate that is to replace it.
    Runs the loader first: the schema and the loader's two rules.
    Then the guard against a second map in the file's folder,
    with ``file`` as the one source.
    Prints ``<file>: ok`` and returns 0 when the map passes.
    """
    path = Path(file)
    try:
        load_shortcodes(path)
        guard_one_map(path.resolve().parent, path)
    except ShortcodeError as error:
        print(f"{path}: {error}")
        return 1
    print(f"{path}: ok")
    return 0


def run_verb(args: argparse.Namespace) -> int:
    """
    Run the ``init``, ``status`` or ``apply`` command ``args`` names.

    Returns its exit code. Raises ValueError for refused input.
    """
    if args.command == "init" and args.kind == "org":
        return run_init_org(args)
    if args.command == "init":
        return run_init_repo(args)
    if args.command == "status" and args.kind == "org":
        return run_status_org(args)
    if args.command == "status" and args.kind == "snapshot":
        return run_status_snapshot(args)
    if args.command == "status":
        return run_status_repo(args)
    return run_apply_repo(args)


def run_org(args: argparse.Namespace) -> int:
    """
    Run the ``org`` command ``args`` names; return its exit code.

    Raises ValueError for a refusal, and what the command raises.
    """
    if args.org_command == "plan":
        return run_org_plan(args)
    if args.org_command == "sync":
        return run_org_sync(args)
    if args.org_command == "release-bot":
        return run_org_release_bot(args)
    if not args.plan:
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
    """
    Validate each order file. Print every violation. Return 1 when any file fails.

    Each file is ``<waybill>/orders/<name>.yml``; the subject's shortcode
    comes from ``<waybill>/shortcodes.json``, and a file without it fails.
    """
    failed = 0
    for name in files:
        path = Path(name)
        try:
            data = yaml.safe_load(path.read_text())
            shortcodes = load_shortcodes(find_shortcodes(path.resolve().parent.parent))
        except (OSError, yaml.YAMLError, ShortcodeError) as error:
            print(f"{path}: cannot check: {error}")
            failed += 1
            continue
        violations = validate_order(data, path.stem, shortcodes)
        if violations:
            failed += 1
            for violation in violations:
                print(f"{path}: {violation}")
        else:
            print(f"{path}: ok")
    return 1 if failed else 0


def run_result_check(files: list[str]) -> int:
    """
    Validate each result file. Print every violation. Return 1 when any file fails.

    Each file is ``<waybill>/results/<order id>.json``.
    """
    raise NotImplementedError


def run_compose(session_root: str | None) -> Composition:
    """
    Compose from the process environment.

    ``session_root`` falls back to ``$SESSION_ROOT``, then the working
    directory. Returns the composition. Raises what the composer raises.
    """
    root, path_dirs = _session(session_root)
    return compose(os.environ, root, Path.home(), path_dirs)


def run_declare(role: str, session_root: str | None) -> Composition:
    """
    Compose ``role`` for a role line, from the process environment.

    ``session_root`` resolves as in ``run_compose``. Returns the composition.
    Raises RoleRefused, with nothing changed, when the line sets nothing.
    """
    root, path_dirs = _session(session_root)
    return declare(role, os.environ, root, Path.home(), path_dirs)


def _session(session_root: str | None) -> tuple[Path, list[Path]]:
    root = Path(session_root or os.environ.get("SESSION_ROOT") or ".").resolve()
    path_dirs = [Path(entry) for entry in os.environ.get("PATH", "").split(os.pathsep)]
    return root, path_dirs
