"""
What ``status org`` and ``apply org`` say once for the whole org.

Finding 4 of the real run of #96 (pull request #125): a repository whose first
commit is not the agent's signed stamp is reported, where "main has commits;
not stamped again" hid it. Finding 5: the plan's limits are said once at org
level instead of per repository, and no step line restates the line below it.
"""

from __future__ import annotations

import json
import re

from pandoscope.org.forge import Run
from pandoscope.org.orgagent import WAITS
from pandoscope.org.records import Record

# Where a NOTE said once for the org starts saying why, and what it is about:
# a limit of the forge's plan (``checks``), the org's plan or the forge's;
# a repository's write that waits on the agent's membership (``orgagent``).
FOLDED = (
    ("{org}'s plan", "plan limits"),
    ("the forge's plan", "plan limits"),
    (WAITS, "agent access"),
)
# A step's own summary of its lines, as ``records`` words it.
SUMMARY = re.compile(r"^\d+ of \d+ points (missing|for a person to do)$")
LAST_PAGE = re.compile(r'[?&]page=(?P<page>\d+)>; rel="last"')


def first_commit(full: str, agent: str, run: Run) -> Record | None:
    """
    Return a NOTE when the first commit on ``full``'s main is not ``agent``'s, signed.

    None when it is: authored by ``agent``'s account and verified by the forge.
    The forge lists commits newest first; the last page holds the first one.
    Raises what ``run`` raises.
    """
    path = f"repos/{full}/commits?sha=main&per_page=1"
    out = run(["gh", "api", "--include", path], None)
    head, _, body = out.partition("\n\n")
    last = LAST_PAGE.search(head)
    if last:
        body = run(["gh", "api", f"{path}&page={last['page']}"], None)
    commits = json.loads(body or "[]")
    if not commits:
        return None
    found = commits[-1]
    author = (found.get("author") or {}).get("login")
    verified = bool(
        ((found.get("commit") or {}).get("verification") or {}).get("verified")
    )
    if author == agent and verified:
        return None
    by = f"by {author}" if author else "by no account of the forge"
    signed = "verified" if verified else "unverified"
    text = (
        f"the first commit on main ({str(found.get('sha'))[:12]}) is {by}, {signed}:"
        f" not {agent}'s signed stamp; apply does not stamp a main that has commits"
    )
    return Record(
        f"{full} first commit",
        "NOTE",
        text,
        f"{agent}, verified",
        f"{author}, {signed}",
    )


def fold(org: str, records: list[Record]) -> list[Record]:
    """
    Return ``records`` with the plan's limits said once, and no summary that restates.

    Every NOTE of a repository that names a limit of the plan, or a write that
    waits on the agent's membership (``FOLDED``), is left out, and one NOTE for
    ``org`` names each with the repositories it holds for, placed before the
    first repository's records.
    A step's "n of m points" record is left out where exactly one record below it
    carries its state: that record says it.
    """
    limits: dict[tuple[str, str], list[str]] = {}
    kept: list[Record] = []
    for index, record in enumerate(records):
        why = _limit(org, record)
        if why is not None:
            repos = limits.setdefault(why, [])
            name = record.what.split()[0].removeprefix(f"{org}/")
            if name not in repos:
                repos.append(name)
            continue
        if SUMMARY.match(record.text) and _said_below(records, index):
            continue
        kept.append(record)
    if not limits:
        return kept
    folded = [
        Record(f"{org} {about}", "NOTE", f"on {', '.join(repos)}: {why}")
        for (about, why), repos in limits.items()
    ]
    first = next(
        (i for i, record in enumerate(kept) if record.what.startswith(f"{org}/")),
        len(kept),
    )
    return [*kept[:first], *folded, *kept[first:]]


def _limit(org: str, record: Record) -> tuple[str, str] | None:
    """
    Return what ``record``, a NOTE of a repository of ``org``, is folded as, and why.

    None for a record that is not folded (``FOLDED``).
    """
    if record.state != "NOTE" or not record.what.startswith(f"{org}/"):
        return None
    for mark, about in FOLDED:
        at = record.text.find(mark.format(org=org))
        if at >= 0:
            return about, record.text[at:]
    return None


def _said_below(records: list[Record], index: int) -> bool:
    """Whether exactly one record of the same step below ``index`` has its state."""
    step = records[index]
    below = [
        record
        for record in records[index + 1 :]
        if record.what == step.what and record.state == step.state
    ]
    return len(below) == 1
