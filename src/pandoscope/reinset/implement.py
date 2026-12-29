"""The implementer's task, composed from the order and the clone (pandoscope#57)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import jinja2

from pandoscope.reinset.order_name import SEPARATOR
from pandoscope.reinset.order_ref import tracking_ref
from pandoscope.reinset.receive import ORDER_BRANCH_PREFIX, WAYBILL, Order
from pandoscope.reinset.review import ReviewError, _check_origin, _default_branch, _git
from pandoscope.reinset.worklist import RESULTS, WorkListError, work_list

# DECISION: an implementer's pass files live beside the composer for now,
# and move into skills with pandoscope/skills#285 (decision 137).
PASS_DIR = Path(__file__).parent / "tasks" / "implementer"
# A role's passes are its pass files (decision 137).
# DECISION: the composer states which subject each pass works on,
# here and nowhere else: a first build an issue, a fix round a pull request.
# git tells the two apart; the order check knows only the number.
# The table stays until pandoscope/pandoscope#66 replaces it; a test holds
# it to the pass files, and docs/compose.md tells the reader of the line.
WORKS_ON_A_PULL_REQUEST = {"build": False, "fix": True}


class ImplementError(Exception):
    """An implementer order whose task cannot be composed."""


def implementer_task(session_root: Path, order: Order) -> str:
    """
    Return the implementer's task: the pass file ``<pass>.md.j2``, rendered.

    The order's pass names the file under ``PASS_DIR`` (decision 137),
    and its subject must fit the pass.
    The pass fix makes a fix round on a pull request of ``order.repo``:
    the file gets the pull request's branch and its work list,
    read from the waybill clone under the session root:
    the findings of the review that the order's ``answers`` names,
    and the open entries of the disposition files that the subject owns,
    as origin's order branch holds them (``worklist.work_list``).
    The pass build makes a first build on an issue:
    the file gets the tickets, the order's base or the default branch,
    and a new branch, ``build_branch``.
    Either file gets ``result``, the order's result file in the waybill clone,
    ``results/<order id>.json``.
    Raises ImplementError in any of the following cases:
    - when the pass has no pass file,
    - when the subject's clone is missing or belongs to another repository,
    - when a ref cannot be read,
    - when the pass is build and the subject a pull request,
      or the pass fix and the subject an issue, naming both,
    - when the composer does not know which subject the pass works on,
    - when no branch or more than one points at a pull request's head,
    - when a fix round's work list is empty, or names a review without findings,
      or a source of it cannot be read,
    - when a fix round finds no disposition folder.
    """
    path = PASS_DIR / f"{order.pass_}.md.j2"
    if not path.is_file():
        msg = f"no implementer pass file at {path}"
        raise ImplementError(msg)
    clone = session_root / order.repo.rsplit("/", 1)[-1]
    if not (clone / ".git").exists():
        msg = f"no clone of the subject's repository {order.repo} at {clone}"
        raise ImplementError(msg)
    try:
        _check_origin(clone, order.repo)
        head = _pull_head(clone, order.number)
        _check_pass(order, head)
        values: dict[str, object] = {
            "id": order.data["id"],
            "model_tier": order.model_tier,
            "subject": order.subject,
            "clone": str(clone),
            # pandoscope#168: the worker writes its part of the result there.
            "result": str(
                session_root / WAYBILL / RESULTS / f"{order.data['id']}.json"
            ),
        }
        if head is None:
            values |= _first_build(clone, order)
        else:
            values |= _fix_round(session_root, clone, order, head)
    except (ReviewError, subprocess.CalledProcessError) as error:
        detail = getattr(error, "stderr", None) or str(error)
        msg = f"cannot compose the task of {order.subject} from {clone}: {detail}"
        raise ImplementError(msg) from error
    env = jinja2.Environment(  # noqa: S701 — the task is Markdown, not HTML
        undefined=jinja2.StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
    )
    return env.from_string(path.read_text()).render(values)


def build_branch(order: Order) -> str:
    """
    Return the branch that a build order's task names.

    The branch is ``claude/<code><n>-implement-<step>``:
    the subject's shortcode and number, then the step,
    the last part of the order's name, so a repeat run (``1b``)
    gets a branch of its own.
    """
    step = str(order.data["id"]).rsplit(SEPARATOR, 1)[-1]
    # DECISION: the composer names the branch, so the task states it.
    # It fits the ticket gate's branch pattern with the subject as its ticket.
    return f"claude/{order.code}{order.number}-implement-{step}"


def _pull_head(clone: Path, number: int) -> str | None:
    """Return the head sha of pull request ``number``, or None when it is an issue."""
    # DECISION: git, not the forge's API, tells a pull request from an issue.
    # The forge numbers both in one sequence (decision 106),
    # and only a pull request has a ref refs/pull/<n>/head.
    listed = _git(clone, "ls-remote", "origin", f"refs/pull/{number}/head")
    return listed.split()[0] if listed else None


def _check_pass(order: Order, head: str | None) -> None:
    """Raise ImplementError when the order's pass and its subject disagree."""
    # The order check knows only the subject's number;
    # git tells the composer what the number is (decision 109).
    on_pull_request = WORKS_ON_A_PULL_REQUEST.get(order.pass_)
    if on_pull_request is None:
        msg = (
            f"the pass file of {order.pass_!r} exists, and the composer does not "
            f"know which subject it works on: {sorted(WORKS_ON_A_PULL_REQUEST)}"
        )
        raise ImplementError(msg)
    if not on_pull_request and head is not None:
        msg = (
            f"the order's pass {order.pass_!r} builds the ticket of an issue, "
            f"and its subject {order.subject} is a pull request"
        )
        raise ImplementError(msg)
    if on_pull_request and head is None:
        msg = (
            f"the order's pass {order.pass_!r} fixes the findings on a pull request, "
            f"and its subject {order.subject} is an issue"
        )
        raise ImplementError(msg)


def _first_build(clone: Path, order: Order) -> dict[str, str]:
    tickets = [order.subject, *(t for t in order.tickets if t != order.subject)]
    return {
        "base": order.base or _default_branch(clone),
        "branch": build_branch(order),
        "tickets": ", ".join(tickets),
    }


def _fix_round(
    session_root: Path, clone: Path, order: Order, head: str
) -> dict[str, object]:
    # The forge keeps a pull request's branch at its head;
    # git names the branch only by that sha.
    heads = _git(clone, "ls-remote", "--heads", "origin").splitlines()
    branches = [
        ref.removeprefix("refs/heads/")
        for sha, ref in (line.split("\t") for line in heads)
        if sha == head
    ]
    if len(branches) != 1:
        found = ", ".join(branches) or "no branch"
        msg = (
            f"the head {head} of {order.subject} needs exactly one branch "
            f"of origin, and found {found}"
        )
        raise ImplementError(msg)
    answers = order.data.get("answers")
    # DECISION:SCOPE — the composer reads the work list at origin's order branch,
    # not in the waybill's tree: the fix of a waybill pull request
    # switches that tree to the pull request's branch (pandoscope#202).
    # The branch holds the entries as the order was placed,
    # and `result end` counts those as given (pandoscope#168),
    # so a status that the worker pushes to main removes no entry from a later run.
    placed = tracking_ref(f"{ORDER_BRANCH_PREFIX}{order.data['id']}")
    try:
        work = work_list(session_root / WAYBILL, order.subject, answers, placed)
    except WorkListError as error:
        msg = f"cannot read the work list of {order.subject}: {error}"
        raise ImplementError(msg) from error
    # DECISION:SCOPE — the composer refuses the work list that order check
    # refuses (pandoscope#164): a session with nothing to fix would start,
    # find nothing and end.
    if work.refused:
        raise ImplementError(work.refusal())
    return {
        "branch": branches[0],
        "dispositions": str(work.dispositions),
        "tickets": ", ".join(order.tickets) or "none",
        "review": work.review,
        "findings": work.findings,
        "entries": work.entries,
    }
