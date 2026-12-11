"""
``status snapshot``: a config pull request's check that its snapshots are in (#88).

An org's config repository runs it on each pull request, under the check name
``configpull.SNAPSHOT_GATE``.
For every member repository whose entry in the org file the pull request
adds or changes, the pull request has to carry the snapshot that a finished
``apply`` took of its newest config commit. A pull request that changes an
org file holding the org section, a comment included, has to carry
``snapshot/org.yml`` from a finished ``apply org`` of its newest config commit
too (the principal, 2026-12-09, #96: anything else in the file, the org
section, the approvers or the agent, would otherwise merge before ``apply``
wrote it). An org file without the org section is one ``apply org`` refuses,
so no such snapshot can come: there a change of the approvers or the agent is
a NOTE (finding 3 of the sonnet review of #130).
It reads git only: no forge call and no credential.
"""

from __future__ import annotations

import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

from pandoscope.org.forge import Run
from pandoscope.org.member import ORG_FILE, SETTINGS_DIR, config_of
from pandoscope.org.orgsection import SECTION_KEY
from pandoscope.org.plan import Repo
from pandoscope.org.planfile import read_agent, read_approvers, read_own_entries
from pandoscope.org.records import VERIFIED, Record, exit_code
from pandoscope.org.snapshot import SNAPSHOT_DIR, committed

# The org's own snapshot, ``snapshot/org.yml``, which ``apply org`` writes.
ORG_SNAPSHOT = "org"


@dataclass(frozen=True)
class OrgFile:
    """
    The org file at one commit.

    ``org`` is the org it names, ``entries`` each entry by name as it reads
    by itself (``read_own_entries``); ``approvers`` and ``agent`` its other keys;
    ``has_section`` whether it holds the org section, which ``apply org`` applies.
    """

    org: str
    entries: dict[str, Repo]
    approvers: list[str]
    agent: str | None
    has_section: bool


@dataclass(frozen=True)
class GateReport:
    """The check's first line, its records and its exit code (``records``)."""

    head: str
    records: list[Record]
    code: int


def default_base(environ: Mapping[str, str]) -> str:
    """
    Return the ref the pull request's range starts from, when ``--base`` is not given.

    ``origin/$GITHUB_BASE_REF`` in a GitHub Actions ``pull_request`` run,
    which sets that variable to the pull request's base branch;
    else ``origin/HEAD``, the config repository's default branch.
    Outside such a run GitHub Actions sets the variable empty.
    """
    branch = environ.get("GITHUB_BASE_REF", "")
    if branch:
        return f"origin/{branch}"
    return "origin/HEAD"


def snapshot_gate(meta: Path, base: str, *, git: Run) -> GateReport:
    """
    Check the pull request from ``base`` to the commit ``meta`` has checked out.

    Its range starts at the merge base of ``base`` and that commit.
    Returns the report: exit 0 when every added or changed entry has its snapshot,
    1 naming each entry whose snapshot is missing, older than its config
    or not from a finished ``apply``.
    Raises ValueError for refused input: a ``base`` git does not know,
    a head without an org file, or an org file that does not hold a valid plan.
    """
    head = _git(meta, git, "rev-parse", "HEAD")
    start = _merge_base(meta, base, head, git)
    after = _org_file_at(meta, head, git)
    if after is None:
        msg = (
            f"{meta} has no {ORG_FILE} at {head[:12]}:"
            " status snapshot checks a checkout of an org's config repository"
        )
        raise ValueError(msg)
    before = _org_file_at(meta, start, git)
    paths = _git(meta, git, "diff", "--name-only", start, head).splitlines()
    newest = config_of(meta, head, git)
    records = [
        _judge(meta, f"{after.org}/{name}", name, how, paths, newest, git)
        for name, how in _changed(before, after)
    ]
    if ORG_FILE in paths and after.has_section:
        apply = "`pandoscope apply org --meta <checkout>`"
        what = f"{after.org} org"
        how = "changes the org file"
        records.append(
            _judge(meta, what, ORG_SNAPSHOT, how, paths, newest, git, apply=apply)
        )
    elif ORG_FILE in paths:
        records += _org_keys_note(before, after)
    records += [_settings_note(path) for path in paths if path.startswith(SETTINGS_DIR)]
    first = (
        f"{meta}: pull request {start[:12]}..{head[:12]}, merging into {base};"
        f" newest config commit {(newest or 'none')[:12]}"
    )
    return GateReport(first, records, exit_code(VERIFIED, records))


def _judge(
    meta: Path,
    what: str,
    name: str,
    how: str,
    paths: list[str],
    newest: str | None,
    git: Run,
    *,
    apply: str | None = None,
) -> Record:
    """
    Return the record of the entry ``name``, which the pull request ``how`` names.

    ``paths`` are the paths the pull request changes;
    ``newest`` is its newest config commit.
    MISSING when its snapshot is not one of them, or the head lacks it;
    MISSING when the snapshot is not from a finished apply (``_unfinished``);
    MISSING when it records a commit the checkout lacks;
    MISSING when the config commit (``config_of``) of the commit it records
    is not ``newest``.
    Raises ValueError when the snapshot holds no mapping.
    """
    path = f"{SNAPSHOT_DIR}/{name}.yml"
    apply = apply or f"`pandoscope apply repo {name} --meta <checkout>`"
    found = committed(meta, name, git) if path in paths else None
    if found is None:
        text = (
            f"{path} is not part of the pull request, which {how}:"
            f" run {apply} from its branch and push the snapshot it writes"
        )
        return Record(what, "MISSING", text)
    taken = found.get("taken")
    unfinished = _unfinished(taken if isinstance(taken, dict) else {})
    if unfinished:
        text = (
            f"{path} is from {unfinished}, not from a finished apply:"
            f" run {apply} again from its branch and push the snapshot it writes"
        )
        return Record(what, "MISSING", text)
    recorded = str(taken.get("config")) if isinstance(taken, dict) else "none"
    if not _holds(meta, recorded, git):
        text = (
            f"{path} records config {recorded[:12]}, which this checkout lacks:"
            f" push the branch, run {apply} again from it"
            " and push the snapshot it writes"
        )
        return Record(what, "MISSING", text)
    # apply records the commit it runs at, which may change no config
    # (a refusal's snapshot commit before the rerun): it counts for its config.
    if config_of(meta, recorded, git) != newest:
        text = (
            f"{path} records config {recorded[:12]}, not the pull request's"
            f" newest config commit {(newest or 'none')[:12]}:"
            f" run {apply} again from its branch and push the snapshot it writes"
        )
        return Record(what, "MISSING", text)
    text = (
        f"{path} is from a finished apply of config {recorded[:12]};"
        f" the pull request {how}"
    )
    return Record(what, "OK", text)


def _org_keys_note(before: OrgFile | None, after: OrgFile) -> list[Record]:
    """
    Return the NOTE of a change of the org file's approvers or agent, if any.

    For an org file without the org section only: neither is a field of an
    entry, each applies to every repository, as a settings file does,
    so the check notes it as it notes one.
    """
    if before is None:
        return []
    keys = [
        key
        for key, old, new in (
            ("approvers", before.approvers, after.approvers),
            ("agent", before.agent, after.agent),
        )
        if old != new
    ]
    if not keys:
        return []
    text = (
        f"the org file's {' and '.join(keys)} changed; this check requires no"
        " snapshot for that: run `pandoscope apply repo <name> --meta <checkout>`"
        " for each repository it applies to"
    )
    return [Record(ORG_FILE, "NOTE", text)]


def _settings_note(path: str) -> Record:
    """
    Return the NOTE of a changed settings file, which the check does not fail on.

    The scope ruling of the check (the principal, 2026-11-30): a settings file
    scopes over many repositories, and requiring each one's snapshot needs an
    org-wide apply, which does not exist yet.
    """
    text = (
        "the org's settings files changed; this check requires no snapshot for"
        " them: run `pandoscope apply repo <name> --meta <checkout>` for each"
        " repository they scope over"
    )
    return Record(path, "NOTE", text)


def _unfinished(taken: dict[str, object]) -> str | None:
    """
    Say what the snapshot that ``taken`` describes is from, unless a finished apply.

    A finished apply took it (``by: apply``) and none of its ``steps`` failed.
    Returns None for a finished apply.
    """
    by = taken.get("by")
    if by == "refusal":
        return "a refusal"
    if by != "apply":
        return f"a run taken by {by!r}"
    steps = taken.get("steps")
    steps = steps if isinstance(steps, list) else []
    # A step is recorded as "<step> <state>"; a step's name may hold a space.
    failed = [
        str(step).removesuffix(" FAILED")
        for step in steps
        if str(step).endswith(" FAILED")
    ]
    if failed:
        return f"an apply whose step {', '.join(failed)} failed"
    return None


def _changed(before: OrgFile | None, after: OrgFile) -> list[tuple[str, str]]:
    """
    Return each entry ``after`` adds or changes over ``before``, with which of the two.

    An entry is compared as the plan reads it, so a file written another way
    with the same entries changes nothing.
    ``before`` None is an org file the base lacks: every entry is added.
    """
    known = before.entries if before else {}
    found = []
    for name, repo in after.entries.items():
        if name not in known:
            found.append((name, "adds the entry"))
        elif known[name] != repo:
            found.append((name, "changes the entry"))
    return found


def _git(meta: Path, git: Run, *args: str) -> str:
    """Return what ``git -C meta args`` prints, stripped."""
    return git(["git", "-C", str(meta), *args], None).strip()


def _holds(meta: Path, sha: str, git: Run) -> bool:
    """
    Return whether ``meta`` holds the commit ``sha``, a hash or a ref.

    Raises what ``git`` raises for anything but a commit it lacks.
    """
    try:
        _git(meta, git, "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}")
    except RuntimeError as error:
        # rev-parse --verify --quiet answers "no" with exit 1 and nothing on stderr.
        if "exit 1)" not in str(error):
            raise
        return False
    return True


def _merge_base(meta: Path, base: str, head: str, git: Run) -> str:
    """
    Return where the pull request from ``base`` to ``head`` starts.

    Raises ValueError, naming the fetch, when git does not know ``base``
    or holds no commit that ``base`` and ``head`` share.
    """
    if not _holds(meta, base, git):
        msg = (
            f"{meta} does not know {base}, the ref the pull request merges into:"
            " fetch it (a CI checkout needs the whole history), or name another"
            " with --base"
        )
        raise ValueError(msg)
    try:
        return _git(meta, git, "merge-base", base, head)
    except RuntimeError as error:
        # merge-base answers "none" with exit 1 and nothing on stderr.
        if "exit 1)" not in str(error):
            raise
        msg = (
            f"in {meta}, {base} and {head} share no commit:"
            " fetch the whole history (a shallow CI checkout lacks it),"
            " or name another base with --base"
        )
        raise ValueError(msg) from error


def _org_file_at(meta: Path, rev: str, git: Run) -> OrgFile | None:
    """
    Return the org file as commit ``rev`` holds it; None when it holds none.

    Raises ValueError when the file does not parse
    or does not hold a valid plan (``read_plan``),
    and what ``git`` raises for anything but a path the commit lacks.
    """
    try:
        text = git(["git", "-C", str(meta), "show", f"{rev}:{ORG_FILE}"], None)
    except RuntimeError as error:
        said = str(error)
        if "does not exist" not in said and "exists on disk, but not in" not in said:
            raise
        return None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        msg = f"{ORG_FILE} at {rev} in {meta}: {error}"
        raise ValueError(msg) from error
    org = data.get("org") if isinstance(data, dict) else None
    if not isinstance(org, str):
        msg = f"{ORG_FILE} at {rev} in {meta} names no org"
        raise ValueError(msg)
    with tempfile.TemporaryDirectory(prefix="pandoscope-gate-") as scratch:
        path = Path(scratch) / ORG_FILE
        path.write_text(text)
        try:
            entries = read_own_entries(path, org)
            approvers, agent = read_approvers(path), read_agent(path)
        except ValueError as error:
            msg = f"{ORG_FILE} at {rev} in {meta}: {error}"
            raise ValueError(msg) from error
    return OrgFile(org, entries, approvers, agent, SECTION_KEY in data)
