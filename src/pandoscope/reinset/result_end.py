"""The end of an implementer's result (pandoscope#168): its state and its work."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pandoscope.reinset.receive import Order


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
    """Stub: end the result of the implementer order that fired the session."""
    raise NotImplementedError


def ended_result(
    session_root: Path, order: Order, start: Mapping[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """Stub: the ended result of ``order`` and the problems that fail it."""
    raise NotImplementedError
