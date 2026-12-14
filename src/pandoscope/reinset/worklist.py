"""The work list of a fix order: a review's findings and open disposition entries."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class WorkListError(Exception):
    """A source of a fix order's work list that cannot be read."""


@dataclass(frozen=True)
class Finding:
    """One finding of a review's result, at its position counted from 0."""

    index: int
    file: str
    line: int
    text: str


@dataclass(frozen=True)
class Entry:
    """One open entry of a disposition file."""

    file: str
    finding: str
    at: str | None
    note: str | None


@dataclass(frozen=True)
class WorkList:
    """The work of a fix order, from both of its sources."""

    subject: str
    review: str | None
    review_source: str
    findings: list[Finding]
    dispositions: Path
    entries: list[Entry]

    @property
    def empty(self) -> bool:
        """Return True when neither source gives the order any work."""
        raise NotImplementedError

    def refusal(self) -> str:
        """Return the message that refuses an empty work list."""
        raise NotImplementedError


def work_list(waybill: Path, subject: str, review: str | None) -> WorkList:
    """Return the work list of a fix order on ``subject`` that answers ``review``."""
    raise NotImplementedError


def fix_violations(data: Mapping[str, Any], waybill: Path) -> list[str]:
    """Return the refusal of a fix order whose work list is empty."""
    raise NotImplementedError
