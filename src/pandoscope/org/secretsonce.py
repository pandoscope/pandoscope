"""
A secret whose file is empty, said once for the org and not again per repository.

``status org`` and ``apply org`` say each empty secret file once, at org level;
each repository's reconcile leaves out its own line about it.
"""

from __future__ import annotations

from pandoscope.org.records import Record


def said_once(org: str, records: list[Record], missing: list[str]) -> list[Record]:
    """
    Return ``records`` without the reconcile lines about the secrets ``missing`` names.

    ``missing`` are the secrets of ``org`` whose files are empty, said at org level.
    A reconcile's own record then counts only the lines it still shows.
    """
    raise NotImplementedError
