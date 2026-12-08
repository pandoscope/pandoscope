"""
The one approval of ``apply org`` (ruling 7 of #96).

The owner approves the whole plan once. Above the question, a summary counts
the creations, the changes and the deletions, and repeats every ``DELETE`` line;
without a deletion the owner types ``yes``, with deletions their number.
"""

from __future__ import annotations

from collections.abc import Callable

from pandoscope.org.records import Record, render_text

Ask = Callable[[str], str]


def creates(record: Record) -> bool:
    """Whether ``record`` is a planned creation: a CHANGE that would create."""
    return record.state == "CHANGE" and (
        record.text.startswith("would create") or record.observed == "absent"
    )


def summary(org: str, records: list[Record]) -> list[Record]:
    """
    Return the summary above the approval: the counts, then each DELETE line again.

    A creation is a CHANGE that would create something (``creates``);
    any other CHANGE is a change.
    """
    created = sum(creates(record) for record in records)
    changed = sum(
        record.state == "CHANGE" and not creates(record) for record in records
    )
    deleted = [record for record in records if record.state == "DELETE"]
    counts = (
        f"{_counted(created, 'creation')}, {_counted(changed, 'change')}"
        f" and {_counted(len(deleted), 'deletion')}"
    )
    lines = [Record(f"{org} summary", "INFO", f"this plan makes {counts}")]
    lines += [
        Record(f"{org} summary", "INFO", f"deletes: {render_text(record)}")
        for record in deleted
    ]
    return lines


def approve(ask: Ask, records: list[Record]) -> bool:
    """
    Ask the owner to approve the plan of ``records``; return whether they did.

    Without a deletion the answer is ``yes``; with deletions, their number.
    """
    deletions = sum(record.state == "DELETE" for record in records)
    if deletions:
        prompt = (
            f"Apply this plan to live, with {deletions} deletions?"
            f" Type {deletions} to approve: "
        )
        return ask(prompt).strip() == str(deletions)
    return ask("Apply this plan to live? Type yes to approve: ").strip() == "yes"


def _counted(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"
