"""
The verb-first commands: ``init``, ``status`` and ``apply repo``, ``status snapshot``.

``status snapshot`` is the config pull request's check (#88); the rest is #77.

Parsed arguments in, printed records out, the exit code back
(``records`` names the codes).
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path

from pandoscope.org import forge, reconcile
from pandoscope.org.agentcommit import as_agent, commit_command, commit_record
from pandoscope.org.apply import Confirm, Show, apply_repo
from pandoscope.org.configpull import adding, config_repo
from pandoscope.org.effective import screen
from pandoscope.org.member import ORG_FILE, Member, resolve
from pandoscope.org.quietstamp import quiet_stamp
from pandoscope.org.reconcilers import config_org
from pandoscope.org.records import Record, render_json, render_text
from pandoscope.org.seed import Stamp
from pandoscope.org.snapshotgate import default_base, snapshot_gate
from pandoscope.org.status import status_repo
from pandoscope.org.wizard import (
    Ask,
    Given,
    draft_entry,
    draft_file,
    no_terminal,
    unanswered,
    write_draft,
)

# The flags of the org commands' generated confs, which a member's reconcile refuses.
GENERATED_FLAGS = ("secrets", "release_bot_app", "release_bot_client_id", "board_url")


def utc_now() -> datetime:
    """Return the time now, in UTC."""
    return datetime.now(UTC)


def terminal_confirm(
    prompt: str = "Apply this plan to live? Type yes to approve: ",
) -> Confirm | None:
    """
    Return how the owner confirms at this terminal, asking ``prompt``; None without one.

    A terminal is a standard input that is a TTY, whatever stdout is:
    a run piped through ``tee`` still asks (finding 1 of the real run of #96).
    The prompt goes to stderr, so stdout holds only the report,
    one JSON object a line under ``--json``.
    """
    ask = terminal_ask()
    if ask is None:
        return None

    def confirm() -> bool:
        return ask(prompt).strip() == "yes"

    return confirm


def terminal_ask() -> Callable[[str], str] | None:
    """
    Return how the owner answers at this terminal; None without one.

    The answer is read from stdin, a TTY; the prompt goes to stderr.
    Stdout is flushed before the prompt is written, and the prompt is flushed
    before the answer is read: piped through ``tee``, stdout is block-buffered,
    and a report still in its buffer would land below the prompt and push it
    out of sight (finding 3 of the second real run of #96).
    """
    if not sys.stdin.isatty():
        return None

    def ask(prompt: str) -> str:
        sys.stdout.flush()
        print(prompt, end="", file=sys.stderr, flush=True)
        return input()

    return ask


def run_status_repo(
    args: argparse.Namespace,
    *,
    run: forge.Run = forge.run,
    git: forge.Run = forge.run,
    exec_: reconcile.Exec = reconcile.run_script,
    now: Callable[[], datetime] = utc_now,
) -> int:
    """
    Run ``status repo`` for parsed ``args``; print its first line and records.

    ``--json`` prints one JSON object per line instead, the first line's first.
    Returns the report's exit code.
    Raises ValueError for refused input: a refused flag, a standalone repository,
    or a member that cannot be resolved.
    """
    member = _member(args, run, git)
    with tempfile.TemporaryDirectory(prefix="pandoscope-status-") as scratch:
        report = status_repo(
            member,
            run=run,
            git=git,
            exec_=exec_,
            workdir=Path(args.workdir or scratch),
            now=now,
        )
    printer(member, as_json=args.json)(report.head, [])
    print_records(report.records, as_json=args.json)
    return report.code


def add_snapshot_parser(
    verb_sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Add ``status snapshot``: the config pull request's check for its snapshots."""
    gate = verb_sub.add_parser(
        "snapshot",
        help="a config pull request's check: every entry it adds or changes carries"
        " the snapshot of a finished apply of its newest config; reads git only",
    )
    gate.add_argument(
        "--meta",
        required=True,
        help="checkout of the org's config repository, at the pull request's head",
    )
    gate.add_argument(
        "--base",
        default=None,
        help="the ref the pull request merges into (default: origin/$GITHUB_BASE_REF"
        " when GitHub Actions sets it, else origin/HEAD)",
    )


def run_status_snapshot(
    args: argparse.Namespace,
    *,
    git: forge.Run = forge.run,
    environ: Mapping[str, str] = os.environ,
) -> int:
    """
    Run ``status snapshot`` for parsed ``args``; print its first line and records.

    ``--base`` defaults as ``snapshotgate.default_base`` says, from ``environ``.
    Returns the check's exit code.
    Raises ValueError for refused input, as ``snapshotgate.snapshot_gate``.
    """
    base = args.base or default_base(environ)
    report = snapshot_gate(Path(args.meta), base, git=git)
    print(report.head)
    print_records(report.records, as_json=False)
    return report.code


def run_apply_repo(
    args: argparse.Namespace,
    *,
    run: forge.Run = forge.run,
    git: forge.Run = forge.run,
    exec_: reconcile.Exec = reconcile.run_script,
    stamp_with: Stamp = quiet_stamp,
    now: Callable[[], datetime] = utc_now,
    confirm: Confirm | None = None,
) -> int:
    """
    Run ``apply repo`` for parsed ``args``; print each phase as it is ready.

    ``confirm`` None asks at this terminal when there is one (``terminal_confirm``).
    Returns the exit code ``apply_repo`` returns.
    Raises ValueError for refused input, as ``run_status_repo``,
    and for uncommitted config.
    """
    member = _member(args, run, git)
    with tempfile.TemporaryDirectory(prefix="pandoscope-apply-") as scratch:
        return apply_repo(
            member,
            run=run,
            git=git,
            exec_=exec_,
            stamp=stamp_with,
            workdir=Path(args.workdir or scratch),
            confirm=confirm or terminal_confirm(),
            now=now,
            show=printer(member, as_json=args.json),
            force=args.force,
        )


def run_init_repo(
    args: argparse.Namespace,
    *,
    run: forge.Run = forge.run,
    git: forge.Run = forge.run,
    ask: Ask | None = None,
    confirm: Confirm | None = None,
) -> int:
    """
    Run the ``init repo`` wizard for parsed ``args``; print its last screen.

    ``ask`` None asks each question at this terminal (``terminal_ask``).

    Without a terminal it asks nothing: a run that lacks a flag the wizard
    would ask for ends with its "not written" line naming each such flag.
    The screen is built from the entry before anything is written,
    then ``confirm`` asks for the one confirmation of its content
    (second-round ruling 4 of #75); only then is the entry written,
    followed by the command that commits it as the org's agent, signed,
    MANUAL where the agent cannot sign yet (``agentcommit``).
    ``confirm`` None asks at this terminal when there is one;
    without one, the screen is shown and nothing is written.
    Returns 0 when the entry was written, 1 when it was not,
    2 without a terminal for a run that lacks a flag.
    Raises ValueError for refused input, a question without a terminal among it,
    and what the screen raises,
    each with the org file unchanged.
    """
    meta = Path(args.meta)
    org = config_org(meta)
    given = Given(
        name=args.name,
        kind=args.kind,
        store=args.store,
        purpose=args.purpose,
        private=args.private,
        agent=args.agent,
        approvers=list(args.approver),
        template_ref=args.template_ref,
    )
    # Point 1 of #97: the terminal is known before the first question.
    confirm = confirm or terminal_confirm(
        f"Write this entry into {meta / ORG_FILE}? Type yes to write: "
    )
    ask = ask or terminal_ask() or input
    if confirm is None:
        lacking = unanswered(meta, given)
        if lacking:
            print(
                "not written: without a terminal init asks nothing, and this run"
                f" lacks {', '.join(lacking)}: give them, or run init at a terminal"
            )
            return 2
        ask = no_terminal
    draft = draft_entry(meta, org, given, run=run, ask=ask)
    with tempfile.TemporaryDirectory(prefix="pandoscope-init-") as scratch:
        member = resolve(draft.name, str(meta), draft_file(draft, Path(scratch)))
        lines = screen(
            member,
            run=run,
            git=git,
            sources=_sources(given),
        )
    for line in lines:
        print(line)
    if confirm is None:
        print(
            "not written: init writes the entry only after one confirmation of"
            " this screen at a terminal; run it there"
        )
        return 1
    if not confirm():
        print(f"not written: {draft.org_file} is unchanged")
        return 1
    # Point 8 of #97: the entry's commit is the agent's, signed, as apply's are.
    agent = as_agent(meta, member.agent, run=run, git=git)
    write_draft(draft)
    print(f"wrote the entry of {draft.name} into {draft.org_file}")
    message = f'-m "feat(org): add {draft.name}"'
    commands = commit_command(meta, ORG_FILE, agent, message)
    lead = (
        "commit the entry as the org's agent, on a branch for its config pull request"
    )
    print(render_text(commit_record(ORG_FILE, lead, commands, agent)))
    print("next, from that branch once its pull request's checks are green:")
    print(lines[-1])
    return 0


def _sources(given: Given) -> dict[str, str]:
    """Where each field of the new entry came from: a flag, asked, or the default."""
    found = {
        "name": given.name,
        "kind": given.kind,
        "store": given.store,
        "purpose": given.purpose,
        "visibility": given.private,
    }
    sources = {
        key: "asked" if value is None else "a flag" for key, value in found.items()
    }
    sources["template_ref"] = "the default" if given.template_ref is None else "a flag"
    return sources


def printer(member: Member, *, as_json: bool) -> Show:
    """
    Return how a phase of a report is printed: its first line, then its records.

    A first line alone (no records) is the report's head;
    as JSON it is a record of its own, so every line of the output is one object.
    A phase with records is named by its first line: in text,
    a heading line of its own (``plan:``, ``refused:``, ``result:``),
    so one phase never runs into the next.
    """

    def show(head: str, records: list[Record]) -> None:
        if not records:
            head_record = Record(member.full, "INFO", head, grade=_grade(head))
            print(render_json(head_record) if as_json else head)
            return
        if not as_json:
            print(f"{head}:")
        print_records(records, as_json=as_json)

    return show


def print_records(records: list[Record], *, as_json: bool) -> None:
    """Print each record on a line of its own: as JSON, or as text."""
    for record in records:
        print(render_json(record) if as_json else render_text(record))


def _grade(head: str) -> str:
    """The grade a first line names after ``grade:``; ``verified`` for apply's."""
    _, found, grade = head.rpartition("grade: ")
    return grade if found else "verified"


def _member(args: argparse.Namespace, run: forge.Run, git: forge.Run) -> Member:
    """
    Return the member repository ``args`` names, refusing the generated confs' flags.

    Raises ValueError for such a flag; for a config checkout without an org file,
    naming the open pull request that adds one (``_no_org_file``);
    and what ``resolve`` raises.
    """
    given = [
        f"--{flag.replace('_', '-')}"
        for flag in GENERATED_FLAGS
        if getattr(args, flag) is not None
    ]
    if given:
        msg = (
            f"{', '.join(given)} refused: a member repository is reconciled"
            " with its org's own settings files and secrets directory, unchanged"
        )
        raise ValueError(msg)
    checkout = Path(args.meta) if args.meta else None
    if checkout and not Path(args.target).is_file():
        if not (checkout / ORG_FILE).exists():
            raise ValueError(_no_org_file(checkout, run, git))
    return resolve(args.target, args.meta)


def _no_org_file(checkout: Path, run: forge.Run, git: forge.Run) -> str:
    """
    Say why ``checkout`` has no org file, and where to run from instead.

    Before the first config pull request merges, the default branch holds no
    org file; the branch of an open pull request that adds it does
    (finding 9 of the trial of #86).
    Raises what ``run`` and ``git`` raise.
    """
    branch = git(["git", "-C", str(checkout), "branch", "--show-current"], None)
    repo = config_repo(checkout, git)
    said = (
        f"{checkout} has no {ORG_FILE} on {branch.strip() or 'the commit checked out'}:"
        " this is the state before the first config pull request merges;"
    )
    pulls = adding(repo, ORG_FILE, run=run)
    if not pulls:
        return (
            f"{said} no open pull request of {repo} adds it:"
            f" `pandoscope init repo --meta {checkout}` writes the org's first one"
        )
    where = "; or ".join(
        f"run from branch {pull.branch} of pull request {pull.url}, which adds it"
        for pull in pulls
    )
    return f"{said} {where}"
