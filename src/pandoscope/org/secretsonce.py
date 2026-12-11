"""
A secret whose file is empty, said once for the org and not again per repository.

``status org`` and ``apply org`` say each empty secret file once, at org level;
each repository's reconcile leaves out its own line about it.
"""

from __future__ import annotations

from dataclasses import replace

from pandoscope.org.records import Record, reconciled


def said_once(org: str, records: list[Record], missing: list[str]) -> list[Record]:
    """
    Return ``records`` without the reconcile lines about the secrets ``missing`` names.

    ``missing`` are the secrets of ``org`` whose files are empty, said at org level.
    A reconcile's own record, the first of its records, then counts only the
    lines it still shows (finding 2 of #137); where it shows none that count,
    it points at the org's secrets lines.
    """
    left = {record.what for record in records if about_missing(record, missing)}
    kept = [record for record in records if not about_missing(record, missing)]
    out: list[Record] = []
    for record in kept:
        if record.what in left:
            left.remove(record.what)
            record = _recounted(org, record, kept)
        out.append(record)
    return out


def about_missing(record: Record, missing: list[str]) -> bool:
    """Whether ``record`` is a reconciler's line about a secret whose file is empty."""
    return (
        record.what.endswith(" reconcile")
        and "credentials:" in record.text
        and record.state in ("MANUAL", "MISSING")
        and any(name in record.text for name in missing)
    )


def _recounted(org: str, step: Record, kept: list[Record]) -> Record:
    """Return ``step``, a reconcile's own record, counting its lines in ``kept``."""
    lines = [r.text for r in kept if r.what == step.what and r is not step]
    pointer = f"its empty secret files are said once, on the {org} secrets lines"
    text = reconciled(lines) or pointer
    return replace(step, text=text)
