"""The claude-code receiver: the waybill order the Routine fired from (waybill#1)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from pandoscope.reinset.order import (
    ShortcodeError,
    find_shortcodes,
    load_shortcodes,
    validate_order,
)
from pandoscope.reinset.order_ref import (
    OrderRefError,
    fetch_untracked,
    read_at,
    tracking_ref,
)

# When the Routine fires on waybill (waybill#1),
# the harness sets the trigger in the environment.
# The order's branch holds the order file.
# The tree of the waybill clone may lack it:
# a review of a waybill pull request switches that clone to the reviewed head
# (pandoscope#128).
TRIGGER_REPO_ENV = "CCR_TRIGGER_REPO"
TRIGGER_HEAD_ENV = "CCR_TRIGGER_HEAD_REF"
WAYBILL = "waybill"
ORDER_BRANCH_PREFIX = "order/"
_TICKET = re.compile(r"^(?P<repo>[^#]+)#(?P<n>\d+)$")


@dataclass(frozen=True)
class Order:
    """
    The waybill order that the Routine fired from (waybill#1).

    The order is the only receiver (ruling 2026-09-23, skills#195).
    It names the role, the model tier, the tickets
    and its subject: the issue or the pull request under work,
    split here into ``repo``, the repository's shortcode ``code`` and ``number``,
    and its pass.
    It may name a base.
    The Routine prompt carries no data.
    """

    path: Path
    data: dict[str, Any]
    role: str
    subject: str
    repo: str
    code: str
    number: int
    base: str | None
    pass_: str
    model_tier: str | None
    tickets: list[str]


class OrderError(Exception):
    """The trigger names an order that the clone cannot supply."""


def _load(text: str) -> Any:
    """
    Return the value that ``text`` holds, as ``yaml.safe_load`` does.

    Raises yaml.YAMLError when ``text`` does not parse,
    whatever the parser raised,
    and when the loader cannot build a value of it,
    whatever the loader raised; the message then names that exception.
    """
    loader = yaml.SafeLoader(text)
    try:
        try:
            node = loader.get_single_node()
        except (ValueError, OverflowError, RecursionError) as error:
            # DECISION:SCOPE — these count as no YAML
            # only while the text is parsed:
            # an escape past Unicode, brackets nested too deep.
            # Python 3.12 raises OverflowError for an escape from \U80000000 up.
            raise yaml.YAMLError(str(error)) from error
        if node is None:
            return None
        try:
            return loader.construct_document(node)
        except yaml.YAMLError:
            raise
        except Exception as error:
            # DECISION:SCOPE — every exception counts,
            # not only those that pandoscope#210 names.
            # The loader reads nothing but the parsed nodes here,
            # so what it raises comes from the text.
            msg = f"the loader cannot build a value: {type(error).__name__}: {error}"
            raise yaml.YAMLError(msg) from error
    finally:
        loader.dispose()


def order_name(env: Mapping[str, str]) -> str | None:
    """
    Return the name of the order that the Routine fired from, or None.

    A name means that a waybill order started the session,
    whether or not its file exists and validates.
    """
    repo = env.get(TRIGGER_REPO_ENV, "")
    head = env.get(TRIGGER_HEAD_ENV, "")
    if repo.rsplit("/", 1)[-1] != WAYBILL or not head.startswith(ORDER_BRANCH_PREFIX):
        return None
    return head[len(ORDER_BRANCH_PREFIX) :]


def find_order(env: Mapping[str, str], session_root: Path) -> Order | None:
    """
    Return the order that the Routine fired from, or None for any other session.

    When the Routine fires on the waybill repository from an
    ``order/<name>`` branch, the trigger names ``orders/<name>.yml``.
    The file and the waybill's ``shortcodes.json`` are read
    from origin's order branch in the clone ``<session_root>/waybill``,
    whatever the clone's tree holds.
    A clone that tracks no ref of the branch fetches it first.
    Raises OrderError when the branch cannot be fetched
    or does not supply the order file,
    and when its ``shortcodes.json`` is missing or broken,
    or a second map stands beside it.
    Raises OrderError when the file is no YAML
    or holds a value that the loader cannot build;
    the error names the file and holds the loader's message.
    Raises OrderError when the
    file departs from the order schema or its name pattern; the error
    names every violated field.
    """
    name = order_name(env)
    if name is None:
        return None
    waybill = session_root / WAYBILL
    rel = f"orders/{name}.yml"
    path = waybill / rel
    branch = f"{ORDER_BRANCH_PREFIX}{name}"
    ref = tracking_ref(branch)
    try:
        # DECISION:SCOPE — the composer fetches the order's branch
        # when the clone tracks no ref of it.
        # pandoscope#128 names the ref,
        # and is silent on how the clone comes by it.
        # The harness checks out the pull request head and tracks no ref,
        # and the composer runs before the session-start step that fetches
        # (measured 2026-12-25).
        # A tracked ref is read as it stands,
        # so a resume needs no origin.
        fetch_untracked(waybill, branch)
        text = read_at(waybill, ref, rel)
    except OrderRefError as error:
        msg = f"the trigger names an order but {path} is missing on {ref}: {error}"
        raise OrderError(msg) from error
    except UnicodeDecodeError as error:
        # DECISION:SCOPE — a file that is no UTF-8 counts as no YAML,
        # though pandoscope#203 names the parser's exception only.
        # git's output is decoded as it is read,
        # so such bytes never reach the parser.
        msg = f"order {path} is no YAML: {error}"
        raise OrderError(msg) from error
    try:
        shortcodes = load_shortcodes(find_shortcodes(waybill, ref))
    except ShortcodeError as error:
        raise OrderError(str(error)) from error
    try:
        data = _load(text)
    except yaml.YAMLError as error:
        # The render quotes the reason in a reply of one line,
        # and the parser's message has several.
        said = " ".join(str(error).split())
        msg = f"order {path} is no YAML: {said}"
        raise OrderError(msg) from error
    violations = validate_order(data, path.stem, shortcodes)
    if violations:
        msg = f"order {path} is off the schema: " + "; ".join(violations)
        raise OrderError(msg)
    match = _TICKET.match(data["subject"])
    assert match is not None  # noqa: S101 — the schema pins the pattern
    repo = match.group("repo")
    return Order(
        path,
        data,
        data["role"],
        data["subject"],
        repo,
        # validate_order fails a subject without a shortcode.
        shortcodes[repo],
        int(match.group("n")),
        data.get("base"),
        data["pass"],
        data.get("model_tier"),
        list(data["tickets"]),
    )
