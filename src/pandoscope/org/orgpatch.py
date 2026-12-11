"""
``apply org --patch`` and ``--staged``: apply a chosen part of the plan (#138).

``--patch`` writes the planned snapshots into the config checkout's working
tree (``orgproject``), runs ``git add -p`` on them, reads back the changes the
index stages (``orgstaged``), checks that they hang together (``orgcoherent``),
and hands ``apply org`` the ``Selection`` its writes are driven by; once they
are made, ``unstage`` resets what was left unstaged. ``--staged`` reads a
selection staged by other means.

Neither runs on the bootstrap, which has no committed snapshot to diff against.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pandoscope.org import orgsnapshot, snapshot
from pandoscope.org.account import Acting
from pandoscope.org.forge import Run
from pandoscope.org.orgcoherent import incoherent
from pandoscope.org.orgconf import OrgConf
from pandoscope.org.orgproject import (
    ORG,
    RECONCILERS,
    TAKEN,
    Change,
    fix_key,
    planned_changes,
    planned_steps,
    project,
)
from pandoscope.org.orgrun import RepoPlan, Source, Tools
from pandoscope.org.orgstaged import path_of, staged_selection
from pandoscope.org.orgstatus import OrgConfig, first_run
from pandoscope.org.records import Record

PATCH = "patch"
STAGED = "staged"
SNAPSHOTS = snapshot.SNAPSHOT_DIR


@dataclass(frozen=True)
class Selection:
    """The changes of the plan the owner staged, of all it plans."""

    chosen: list[Change]
    planned: list[Change]

    def has(self, name: str, section: str, key: str | None = None) -> bool:
        """Whether a change of ``name``'s ``section`` (and ``key``) is chosen."""
        return any(
            c.name == name and c.section == section and key in (None, c.key)
            for c in self.chosen
        )

    def touches(self, name: str) -> bool:
        """Whether any change of the snapshot ``name`` is chosen."""
        return any(change.name == name for change in self.chosen)

    def leaves_stamp(self, name: str) -> bool:
        """Whether the plan stamps ``name`` and the stamp is not chosen."""
        stamps = [c for c in self.planned if c.name == name and c.section == TAKEN]
        return any(stamp not in self.chosen for stamp in stamps)

    def org_keys(self) -> set[tuple[str, str]]:
        """The org-level variables and secrets chosen, as section and name."""
        return {(c.section, c.key) for c in self.chosen if c.name == ORG}

    def gate(self, name: str, conf: OrgConf) -> Callable[[str, str], bool] | None:
        """
        Whether a reconciler's fix on ``name`` is chosen; None for every fix.

        A repository the run creates is reconciled whole (``orgcoherent``).
        """
        if self.has(name, "present"):
            return None
        keys = {(c.section, c.key) for c in self.chosen if c.name == name}

        def chosen(reconciler: str, fix: str) -> bool:
            found = fix_key(name, reconciler, fix, conf)
            return found is not None and found[:2] in keys

        return chosen


def require_selectable(config: OrgConfig, git: Run, mode: str) -> None:
    """
    Refuse ``--patch`` and ``--staged`` on the bootstrap and its finish.

    Raises ValueError, before any forge call, when the config commits no
    ``snapshot/org.yml``: there is nothing committed to diff against.
    """
    if not first_run(config, git):
        return
    msg = (
        f"apply org --{mode} chooses parts of the plan by their diff against the"
        f" committed snapshots, and {config.meta} commits no {path_of(ORG)}: the"
        " bootstrap has nothing committed to diff against;"
        f" run apply org without --{mode}"
    )
    raise ValueError(msg)


def require_only_snapshots(meta: Path, git: Run) -> None:
    """
    Refuse a config checkout with a change outside ``snapshot/``, before any forge call.

    The snapshots may hold a selection, staged or not.
    Raises ValueError naming the paths.
    """
    every = git(["git", "-C", str(meta), "status", "--porcelain", "-uall"], None)
    paths = [line[3:] for line in every.splitlines() if line.strip()]
    outside = [path for path in paths if not path.startswith(f"{SNAPSHOTS}/")]
    if outside:
        msg = (
            f"the config checkout {meta} has uncommitted changes outside"
            f" {SNAPSHOTS}/; apply applies committed config only: {', '.join(outside)}"
        )
        raise ValueError(msg)


def choose(
    config: OrgConfig,
    account: Acting,
    tools: Tools,
    source: Source,
    plan: tuple[list[Record], list[RepoPlan], OrgConf],
    at: str,
    mode: str,
) -> Selection | int:
    """
    Return the part of the plan the index stages, or the exit code of a stop.

    ``plan`` is the org-level records, each repository's plan and the conf
    they reconcile. ``--patch`` writes the planned snapshots and stages with
    ``tools.stage``; ``--staged`` writes them only where nothing is staged
    yet, and stops for the owner to stage. A selection that does not hang
    together stops with 2, an empty one with 1; each says so.
    Raises ValueError for ``--patch`` without ``tools.stage``, and what
    ``tools.git`` raises.
    """
    org, meta, git = config.org, config.meta, tools.git
    org_recs, repos, conf = plan
    changes = planned_changes(config, org_recs, repos, conf)
    bases = _bases(config, repos, git)
    staged = git(
        ["git", "-C", str(meta), "diff", "--cached", "--name-only", "--", SNAPSHOTS],
        None,
    ).strip()
    if mode == PATCH or not staged:
        git(["git", "-C", str(meta), "reset", "-q", "--", SNAPSHOTS], None)
        _write(config, account, source, at, bases, repos, changes)
    # DECISION:SCOPE — --staged needs the planned snapshots to stage from;
    # with nothing staged it writes them and stops, rather than refusing.
    if mode == STAGED and not staged:
        text = (
            f"the planned snapshots are in {meta / SNAPSHOTS}: stage the parts to"
            " apply (an editor, a GUI, git add -p), then run apply org --staged"
            " again; nothing written"
        )
        tools.show("not applied", [Record(org, "INFO", text)])
        return 1
    if mode == PATCH:
        if tools.stage is None:
            msg = "apply org --patch needs a way to run git add -p; none was given"
            raise ValueError(msg)
        tools.stage(meta, [path_of(name) for name in bases])
    chosen, problems = staged_selection(meta, git, bases, changes)
    problems += incoherent(config, changes, chosen)
    if problems:
        # DECISION:SCOPE — a refused selection stays staged, for the owner to
        # change and apply with --staged; the line says how to drop it.
        keep = (
            f"the selection stays staged in {meta}: change it and run apply org"
            f" --staged, or drop it: `git -C {meta} reset -q -- {SNAPSHOTS}"
            f" && git -C {meta} checkout -- {SNAPSHOTS}`"
        )
        said = [Record(org, "INFO", f"refused before any write: {p}") for p in problems]
        tools.show("refused", [*said, Record(org, "INFO", keep)])
        return 2
    if not chosen:
        text = f"nothing is staged in {meta / SNAPSHOTS}: nothing written"
        tools.show("not applied", [Record(org, "INFO", text)])
        return 1
    return Selection(chosen, changes)


def _bases(
    config: OrgConfig, repos: list[RepoPlan], git: Run
) -> dict[str, dict[str, Any] | None]:
    """What each snapshot's projection starts from: the committed one, else live."""
    bases: dict[str, dict[str, Any] | None] = {
        ORG: orgsnapshot.committed(config.meta, git)
    }
    for item in repos:
        name = item.member.repo.name
        held = snapshot.committed(config.meta, name, git)
        bases[name] = held if held is not None else item.live
    return bases


def _write(
    config: OrgConfig,
    account: Acting,
    source: Source,
    at: str,
    bases: dict[str, dict[str, Any] | None],
    repos: list[RepoPlan],
    changes: list[Change],
) -> None:
    """Write every planned snapshot into the working tree of the config checkout."""
    meta = config.meta
    taken = {"by": "apply", "config": source.sha, "at": at, "login": account.login}
    mine = [change for change in changes if change.name == ORG]
    observed = project(bases[ORG], mine)
    orgsnapshot.write(meta, config.org, observed, {**taken, "steps": []})
    for item in repos:
        name = item.member.repo.name
        mine = [change for change in changes if change.name == name]
        observed = project(bases[name], mine)
        snapshot.write(meta, name, observed, {**taken, "steps": planned_steps(item)})


def smaller(org: str, records: list[Record], selection: Selection) -> list[Record]:
    """
    Return the plan of ``records`` cut to ``selection``.

    A record a chosen change comes from is kept, and one a change left out
    comes from goes, whatever its state: a repository whose creation is left
    out goes whole. A CHANGE or DELETE no change comes from goes too: a
    reconcile's count of its changes, as its lines say each; and a change no
    snapshot shows (the agent's invitation, a board adopted into the org
    file, a managed app's coverage), which cannot be chosen: a NOTE names each.
    """
    # DECISION:SCOPE — a change no snapshot shows cannot be staged, so --patch
    # never writes it: said in a NOTE, left to a run without --patch.
    picked = {source for change in selection.chosen for source in change.sources}
    sourced = {source for change in selection.planned for source in change.sources}
    kept: list[Record] = []
    left: list[str] = []
    for record in records:
        key = (record.what, record.text)
        if key in picked:
            kept.append(record)
        elif key in sourced:
            continue
        elif record.state not in ("CHANGE", "DELETE"):
            kept.append(record)
        elif not _count(record):
            left.append(f"{record.what} ({record.text})")
    if left:
        text = (
            f"left out, as no snapshot shows them and --patch cannot choose them:"
            f" {'; '.join(left)}; apply org without --patch applies them"
        )
        kept.append(Record(org, "NOTE", text))
    return kept


def _count(record: Record) -> bool:
    """Whether ``record`` is a reconcile's count of its changes, not one of them."""
    prefixes = tuple(f"{name}: " for name in RECONCILERS)
    return record.what.endswith(" reconcile") and not record.text.startswith(prefixes)


def unstage(meta: Path, git: Run) -> None:
    """Reset the index's snapshots: what stayed unstaged is overwritten next."""
    git(["git", "-C", str(meta), "reset", "-q", "--", SNAPSHOTS], None)


def add_patch(meta: Path, paths: list[str]) -> None:
    """
    Run ``git add -p`` on ``paths`` of ``meta`` at this terminal.

    A snapshot git does not track yet is added with ``--intent-to-add`` first,
    so ``git add -p`` offers its lines too.
    Raises CalledProcessError where git fails.
    """
    base = ["git", "-C", str(meta), "add"]
    subprocess.run([*base, "--intent-to-add", "--", *paths], check=True)  # noqa: S603
    subprocess.run([*base, "-p", "--", *paths], check=True)  # noqa: S603
