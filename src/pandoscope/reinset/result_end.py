"""The end of an implementer's result (pandoscope#168): its state and its work."""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pandoscope.reinset.implement import WORKS_ON_A_PULL_REQUEST, build_branch
from pandoscope.reinset.order_ref import tracking_ref
from pandoscope.reinset.receive import (
    ORDER_BRANCH_PREFIX,
    WAYBILL,
    Order,
    OrderError,
    find_order,
)
from pandoscope.reinset.result import validate_result
from pandoscope.reinset.result_push import PushError, push_result
from pandoscope.reinset.review import (
    ReviewError,
    _check_origin,
    _default_branch,
    _git,
)
from pandoscope.reinset.worklist import (
    OPEN,
    RESULTS,
    WorkListError,
    open_entries_at,
    owned_statuses_at,
    work_list,
)

SESSION_ENV = "CLAUDE_CODE_REMOTE_SESSION_ID"
# The fields the session start writes (pandoscope/skills, order/start.mjs).
START_FIELDS = ("order_id", "role", "session_id", "checkouts")
# The fields the end writes. What the worker wrote under these names is dropped;
# `session_url` is forbidden by the schema, and the start writes none.
DRIVER_FIELDS = frozenset(
    {
        *START_FIELDS,
        "state",
        "error",
        "pass",
        "model_tier",
        "branch",
        "head",
        "pr",
        "entries",
        "session_url",
    }
)
WORKER_KEYS = ("tickets_read", "discoveries")


class ResultEndError(Exception):
    """An implementer's result that cannot be ended."""


@dataclass(frozen=True)
class Ended:
    """
    The result an implementer's session ended with, and where it went.

    ``pushed`` is the commit on the order's branch,
    or None when origin's order branch held this result already.
    ``problems`` say why the state is ``failed``; empty for ``complete``.
    """

    order_id: str
    result: dict[str, Any]
    pushed: str | None
    problems: list[str]


def end_result(session_root: Path, env: Mapping[str, str]) -> Ended | None:
    """
    End the result of the implementer order that fired the session, and push it.

    The order is the one ``find_order`` reads from ``env``.
    The start record is ``results/<order id>.json`` on origin's order branch:
    its session must be the one ``env`` names in ``CLAUDE_CODE_REMOTE_SESSION_ID``.
    ``ended_result`` gives the result, and ``push_result`` commits it
    on the order's branch and pushes it.
    Returns None, and writes nothing, for a session without an order
    and for an order of another role: the review driver ends a reviewer's result.
    Raises ResultEndError when the order cannot be read,
    when the harness names no session as ``cse_<id>``,
    when origin's order branch holds no start record or another session's,
    and when the push fails.
    Work that cannot be read is a failed end, pushed all the same.
    """
    try:
        order = find_order(env, session_root)
    except OrderError as error:
        msg = f"cannot read the order: {error}"
        raise ResultEndError(msg) from error
    if order is None or order.role != "implementer":
        return None
    session = _session_of(env)
    order_id = str(order.data["id"])
    waybill = session_root / WAYBILL
    start = _start_record(waybill, order_id)
    if start.get("session_id") != session:
        msg = (
            f"the result of {order_id} on {ORDER_BRANCH_PREFIX}{order_id} "
            f"is the session {start.get('session_id')}'s, not {session}'s"
        )
        raise ResultEndError(msg)
    result, problems = ended_result(session_root, order, start)
    try:
        pushed = push_result(waybill, order_id, result)
    except PushError as error:
        msg = f"cannot push the result of {order_id}: {error}"
        raise ResultEndError(msg) from error
    return Ended(order_id, result, pushed, problems)


def ended_result(
    session_root: Path, order: Order, start: Mapping[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """
    Return the ended result of ``order`` and the problems that fail it.

    The worker's keys come from its file in the waybill clone,
    ``<session_root>/waybill/results/<order id>.json``;
    the start's fields, from ``start``, win over what the worker wrote,
    and so do the fields this end writes.
    The end reads the work from git:
    a build, from the branch that ``build_branch`` names (``_build_work``),
    a fix, from its pull request and its work list (``_fix_work``).
    Returns the state ``complete`` with no problem when every check holds
    and the result passes the schema.
    Returns the state ``failed`` otherwise, with ``error`` joining the problems;
    a worker's key that departs from the schema is left out of a failed result.
    Work that cannot be read fails the result and raises nothing:
    a missing clone of the subject's repository, or one of another repository,
    a fetch or ls-remote that git cannot do,
    a pull request that origin lacks, and a work list that cannot be read.
    """
    order_id = str(order.data["id"])
    worker, problems = _worker_keys(
        session_root / WAYBILL / RESULTS / f"{order_id}.json"
    )
    try:
        # The composer's table says which pass works on a pull request.
        if WORKS_ON_A_PULL_REQUEST.get(order.pass_):
            fields, found = _fix_work(session_root, order, worker)
        else:
            fields, found = _build_work(session_root, order)
    except (
        ResultEndError,
        ReviewError,
        WorkListError,
        subprocess.CalledProcessError,
    ) as error:
        # The end goes to the waybill, not to the repository it could not read:
        # a failed end, naming what could not be read, is pushed all the same.
        detail = (getattr(error, "stderr", None) or str(error)).strip()
        fields, found = {}, [f"cannot read the work of {order_id}: {detail}"]
    problems += found
    ended = {
        **{field: start[field] for field in START_FIELDS},
        "pass": order.pass_,
        "model_tier": order.model_tier,
        **fields,
    }
    # DECISION: a worker's key off the schema stays out of the result,
    # whatever else failed, so that the failed end still passes the result check;
    # the worker's other keys stay, and the error names each key left out.
    worker, off = _on_schema(worker, ended)
    problems += off
    if not problems:
        complete = {**worker, **ended, "state": "complete"}
        violations = validate_result(complete)
        if not violations:
            return complete, []
        problems = [f"the result departs from the schema: {v}" for v in violations]
    failed = {**worker, **ended, "state": "failed", "error": "; ".join(problems)}
    return failed, problems


def _on_schema(
    worker: Mapping[str, Any], ended: Mapping[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """
    The worker's keys that the schema takes, and a problem per key it refuses.

    A key is refused when a failed result of ``ended`` and the worker's keys
    departs from the schema at that key.
    """
    probe = {**worker, **ended, "state": "failed", "error": "probe"}
    refused: dict[str, list[str]] = {}
    for violation in validate_result(probe):
        key = violation.split(":", 1)[0].split("/", 1)[0]
        if key in worker:
            refused.setdefault(key, []).append(violation)
    kept = {key: value for key, value in worker.items() if key not in refused}
    problems = [
        f"the worker's `{key}` departs from the schema: {'; '.join(violations)}"
        for key, violations in refused.items()
    ]
    return kept, problems


def _session_of(env: Mapping[str, str]) -> str:
    """
    The session's id as the result writes it, ``session_<id>``.

    Mirrors ``sessionIdentity`` of pandoscope/skills,
    original/thread-ledger/order/start.mjs, the side that writes the start record.
    """
    remote = env.get(SESSION_ENV, "")
    match = re.fullmatch(r"cse_(\w+)", remote)
    if match is None:
        found = f'is "{remote}", not cse_<id>' if remote else "is unset"
        msg = f"{SESSION_ENV} {found}: the harness names the session there"
        raise ResultEndError(msg)
    return f"session_{match.group(1)}"


def _start_record(waybill: Path, order_id: str) -> dict[str, Any]:
    """The result on origin's order branch, as the session start left it."""
    branch = f"{ORDER_BRANCH_PREFIX}{order_id}"
    rel = f"{RESULTS}/{order_id}.json"
    try:
        _git(waybill, "fetch", "-q", "origin", f"refs/heads/{branch}")
        text = _git(waybill, "show", f"FETCH_HEAD:{rel}")
        data = json.loads(text)
    except (subprocess.CalledProcessError, json.JSONDecodeError) as error:
        detail = getattr(error, "stderr", None) or str(error)
        msg = f"no start record {rel} on the branch {branch} of origin: {detail}"
        raise ResultEndError(msg) from error
    if not isinstance(data, dict) or not all(f in data for f in START_FIELDS):
        msg = f"no start record {rel} on the branch {branch} of origin: {data!r}"
        raise ResultEndError(msg)
    return data


def _worker_keys(path: Path) -> tuple[dict[str, Any], list[str]]:
    """The keys the worker wrote into ``path``, and what it left out."""
    if not path.is_file():
        return {}, [f"the worker wrote no result at {path}"]
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as error:
        return {}, [f"the worker's result {path} is no JSON: {error}"]
    if not isinstance(data, dict):
        return {}, [f"the worker's result {path} is no JSON object"]
    worker = {key: value for key, value in data.items() if key not in DRIVER_FIELDS}
    missing = [
        f"the worker wrote no `{key}` into {path}"
        for key in WORKER_KEYS
        if key not in worker
    ]
    return worker, missing


def _clone(session_root: Path, order: Order) -> Path:
    """The clone of the subject's repository; raise when it is missing or another's."""
    clone = session_root / order.repo.rsplit("/", 1)[-1]
    if not (clone / ".git").exists():
        msg = f"no clone of the subject's repository {order.repo} at {clone}"
        raise ResultEndError(msg)
    _check_origin(clone, order.repo)
    return clone


def _build_work(session_root: Path, order: Order) -> tuple[dict[str, Any], list[str]]:
    """
    The branch, head and pull request a build left, and what it did not do.

    The build is done when its branch is on origin, holds a commit over the base,
    and a pull request of origin has the branch's head as its own.
    """
    clone = _clone(session_root, order)
    branch = build_branch(order)
    fields: dict[str, Any] = {"branch": branch}
    head = _remote_ref(clone, f"refs/heads/{branch}")
    if head is None:
        return fields, [f"the branch {branch} is not on origin of {order.repo}"]
    fields["head"] = head
    base = order.base or _default_branch(clone)
    _git(
        clone,
        "fetch",
        "-q",
        "origin",
        f"+refs/heads/{base}:refs/remotes/origin/{base}",
        f"+refs/heads/{branch}:refs/remotes/origin/{branch}",
    )
    problems = []
    if _git(clone, "rev-list", "--count", f"refs/remotes/origin/{base}..{head}") == "0":
        problems.append(f"the branch {branch} holds no commit over {base}")
    pulls = _pulls_at(clone, head)
    if pulls:
        fields["pr"] = f"{order.repo}#{pulls[0]}"
    else:
        problems.append(
            f"no pull request of {order.repo} has the head {head[:7]} of {branch}"
        )
    return fields, problems


def _remote_ref(clone: Path, ref: str) -> str | None:
    """The sha of ``ref`` on origin, or None when origin has no such ref."""
    for line in _git(clone, "ls-remote", "origin", ref).splitlines():
        sha, name = line.split("\t")
        if name == ref:
            return sha
    return None


def _pulls_at(clone: Path, head: str) -> list[int]:
    """The numbers of origin's pull requests whose head is ``head``, lowest first."""
    # DECISION: git, not the forge's API, finds the pull request:
    # the forge keeps refs/pull/<n>/head at each pull request's head.
    listed = _git(clone, "ls-remote", "origin", "refs/pull/*/head").splitlines()
    numbers = []
    for line in listed:
        sha, name = line.split("\t")
        match = re.fullmatch(r"refs/pull/(\d+)/head", name)
        if sha == head and match is not None:
            numbers.append(int(match.group(1)))
    return sorted(numbers)


def _fix_work(
    session_root: Path, order: Order, worker: Mapping[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """
    The pull request's head, the entries of a fix, and what it did not do.

    The work list and the entries are read at origin's order branch,
    as the composer reads them, whatever the waybill clone has checked out.
    ``dispositions`` is empty when the worker wrote none;
    the worker's own dispositions are its key, not a field of the end.

    The fix is done when every finding of the review it answers has one disposition,
    every addressed commit lies in the pull request's base..head,
    and every disposition entry it was given has left ``open``.
    """
    clone = _clone(session_root, order)
    ref = f"refs/pull/{order.number}/head"
    head = _remote_ref(clone, ref)
    if head is None:
        msg = f"origin of {order.repo} has no {ref}: {order.subject} is no pull request"
        raise ResultEndError(msg)
    base = order.base or _default_branch(clone)
    _git(
        clone,
        "fetch",
        "-q",
        "origin",
        ref,
        f"+refs/heads/{base}:refs/remotes/origin/{base}",
    )
    waybill = session_root / WAYBILL
    # A fix of a waybill pull request switches the clone to that pull request's
    # branch, so the tree may lack the review's result (pandoscope#219).
    branch = f"{ORDER_BRANCH_PREFIX}{order.data['id']}"
    placed = tracking_ref(branch)
    _git(waybill, "fetch", "-q", "origin", f"+refs/heads/{branch}:{placed}")
    work = work_list(waybill, order.subject, order.data.get("answers"), placed)
    dispositions = worker.get("dispositions", [])
    fields: dict[str, Any] = {"pr": order.subject, "head": head}
    if "dispositions" not in worker:
        fields["dispositions"] = []
    # The worker's own dispositions stay its key, which `_on_schema` checks:
    # a list off the schema stays out of the result.
    problems = _disposition_problems(
        clone,
        order,
        (f"refs/remotes/origin/{base}", head),
        work.review,
        {f.index for f in work.findings},
        dispositions,
    )
    entries, entry_problems = _entries(waybill, order, placed)
    if entries:
        fields["entries"] = entries
    return fields, problems + entry_problems


def _disposition_problems(
    clone: Path,
    order: Order,
    span: tuple[str, str],
    review: str | None,
    given: set[int],
    dispositions: Any,
) -> list[str]:
    """
    What keeps the dispositions from answering each finding once, on the pull request.

    ``span`` is the pull request's base and head:
    an addressed commit must lie in ``base..head``.
    """
    head = span[1]
    if not isinstance(dispositions, list):
        return [f"the worker's `dispositions` are no list: {dispositions!r}"]
    answered = Counter(
        item.get("finding") for item in dispositions if isinstance(item, dict)
    )
    problems = [
        f"finding {index} of the review {review} has no disposition"
        for index in sorted(given - set(answered))
    ]
    problems += [
        f"a disposition answers finding {index}, which the review {review} lacks"
        for index in sorted(set(answered) - given, key=str)
    ]
    problems += [
        f"finding {index} is answered twice"
        for index, count in sorted(answered.items(), key=lambda pair: str(pair[0]))
        if count > 1
    ]
    for item in dispositions:
        if not isinstance(item, dict) or item.get("disposition") != "addressed":
            continue
        commit = str(item.get("commit"))
        if not _on_pull_request(clone, commit, span):
            problems.append(
                f"the commit {commit} of finding {item.get('finding')} "
                f"is not on {order.subject} at {head[:7]}"
            )
    return problems


def _on_pull_request(clone: Path, commit: str, span: tuple[str, str]) -> bool:
    """
    Whether ``commit`` lies in ``base..head`` of ``span``; an unknown commit does not.

    A commit the base held already, before the branch was cut or since,
    is not the pull request's.
    """
    base, head = span
    return _is_ancestor(clone, commit, head) and not _is_ancestor(clone, commit, base)


def _is_ancestor(clone: Path, commit: str, tip: str) -> bool:
    """Whether ``commit`` is ``tip`` or behind it; an unknown commit is not."""
    run = subprocess.run(  # noqa: S603
        ["git", "-C", str(clone), "merge-base", "--is-ancestor", commit, tip],  # noqa: S607
        check=False,
        capture_output=True,
    )
    return run.returncode == 0


def _entries(
    waybill: Path, order: Order, placed: str
) -> tuple[list[dict[str, str]], list[str]]:
    """
    Each disposition entry the fix was given, with its status on the default branch.

    The entries given are those open at ``placed``,
    the tracking ref of origin's order branch,
    as the order was placed: an entry the worker changed in the clone alone
    counts as given and as open.
    The status is read from the default branch of origin,
    where the worker pushes it.
    """
    main = _default_branch(waybill)
    _git(
        waybill,
        "fetch",
        "-q",
        "origin",
        f"+refs/heads/{main}:refs/remotes/origin/{main}",
    )
    given = open_entries_at(waybill, placed, order.subject)
    if not given:
        return [], []
    statuses = owned_statuses_at(waybill, f"refs/remotes/origin/{main}", order.subject)
    entries = []
    problems = []
    for entry in given:
        status = statuses.get((entry.file, entry.finding))
        if status is None:
            problems.append(
                f"the entry of finding {entry.finding} in {entry.file} "
                f"is gone from {main}"
            )
            continue
        entries.append({"file": entry.file, "finding": entry.finding, "status": status})
        # DECISION:SCOPE — an entry that several pull requests own stays open
        # until all of them fixed it (dispositions/README.md of the waybill),
        # and reads here as work not done.
        if status == OPEN:
            problems.append(
                f"the entry of finding {entry.finding} in {entry.file} "
                f"is still `{OPEN}` on {main}"
            )
    return entries, problems


# `pandoscope result end` exits 2 on a failed end, which it has pushed.
FAILED_END = 2


def run_result_end(session_root: str | None) -> int:
    """
    End the result of the implementer order that fired the session, and push it.

    ``session_root`` falls back to ``$SESSION_ROOT``, then the working directory;
    the order and the session come from the process environment
    (``result_end.end_result``).
    Prints ``result end: <order id>: <state>, pushed <sha> to order/<order id>``,
    or ``..., order/<order id> holds it already`` when nothing was pushed,
    then one line ``result end: <order id>: failed because <problem>`` per problem.
    Prints nothing for a session without an implementer order.
    Returns 0 on a complete end and without an implementer order,
    2 on a failed end, which is pushed all the same,
    and 1, printing ``result end: cannot end the result: <error>``,
    when the result cannot be ended or pushed.
    """
    root = Path(session_root or os.environ.get("SESSION_ROOT") or ".").resolve()
    try:
        ended = end_result(root, os.environ)
    except ResultEndError as error:
        print(f"result end: cannot end the result: {error}")
        return 1
    if ended is None:
        return 0
    state = ended.result["state"]
    branch = f"order/{ended.order_id}"
    if ended.pushed is None:
        where = f"{branch} holds it already"
    else:
        where = f"pushed {ended.pushed[:7]} to {branch}"
    print(f"result end: {ended.order_id}: {state}, {where}")
    for problem in ended.problems:
        print(f"result end: {ended.order_id}: failed because {problem}")
    return FAILED_END if ended.problems else 0
