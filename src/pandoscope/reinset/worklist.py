"""The work list of a fix order: a review's findings and open disposition entries."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from pandoscope.reinset.receive import ORDER_BRANCH_PREFIX

RESULTS = "results"
DISPOSITIONS = "dispositions"
OPEN = "open"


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
    """One open entry of a disposition file: the file's name and the entry's fields."""

    file: str
    finding: str
    at: str | None
    note: str | None


@dataclass(frozen=True)
class WorkList:
    """
    The work of a fix order on ``subject``, from both of its sources.

    ``review`` is the review order that the fix answers, or None.
    ``review_source`` says where its result was read,
    or where it was looked for when ``review_found`` is False.
    ``entries`` are the open entries under ``dispositions`` that ``subject`` owns.
    ``ref`` is the ref of the waybill clone that they were read at,
    or None for its tree.
    """

    subject: str
    review: str | None
    review_found: bool
    review_source: str
    findings: list[Finding]
    dispositions: Path
    entries: list[Entry]
    ref: str | None = None

    @property
    def refused(self) -> bool:
        """
        Return True when the order may not take this work list.

        That is when the order names a review whose result holds no finding
        or does not exist, whatever the disposition entries hold,
        and when neither source gives the order any work.
        """
        if self.review is not None and not self.findings:
            return True
        return not self.findings and not self.entries

    def refusal(self) -> str:
        """
        Return the message that refuses the work list.

        It names what each source held and says what to do.
        """
        folder = str(self.dispositions)
        if self.ref is not None:
            folder = f"{folder} at {self.ref}"
        if self.review is None:
            review = "it names no review in `answers`"
        elif not self.review_found:
            review = (
                f"the result of the review {self.review} does not exist: "
                f"looked for {self.review_source}"
            )
        else:
            review = (
                f"the result of the review {self.review}, {self.review_source}, "
                "holds no finding"
            )
        if self.review is not None and self.entries:
            return (
                f"the fix order has no work from the review it names: {review}; "
                "a fix order that names a review in `answers` is refused "
                "without that review's findings, "
                "whatever the disposition files hold; "
                "name a review with findings in `answers`, "
                f"or drop `answers` to work on the open entries of {self.subject} "
                f"under {folder}"
            )
        return (
            f"the fix order has no work: {review}, "
            f"and no disposition file under {folder} has an entry "
            f"with `status: {OPEN}` whose `owner` lists {self.subject}; "
            "name a review with findings in `answers`, "
            "or write a disposition entry first"
        )


def fix_violations(data: Mapping[str, Any], waybill: Path) -> list[str]:
    """
    Return the refusal of a fix order whose work list is refused.

    ``data`` is an order that validates; ``waybill`` is the waybill's checkout.
    Returns an empty list for an order that is no fix,
    without reading anything of the waybill,
    and for a fix order with work.
    Returns one violation, ``work list: <refusal>``, for a fix order without work,
    and for a fix order that names a review without findings (``WorkList.refused``).
    Raises WorkListError as ``work_list`` does.
    """
    if data.get("role") != "implementer" or data.get("pass") != "fix":
        return []
    work = work_list(waybill, str(data["subject"]), data.get("answers"))
    if work.refused:
        return [f"work list: {work.refusal()}"]
    return []


def work_list(
    waybill: Path, subject: str, review: str | None, ref: str | None = None
) -> WorkList:
    """
    Return the work list of a fix order on ``subject`` that answers ``review``.

    ``waybill`` is a checkout of the waybill.
    The entries come from ``<waybill>/dispositions/*.yml``:
    every entry with ``status: open`` whose ``owner`` lists ``subject``.
    The findings come from the result of ``review``, when it is not None,
    as ``review_result`` finds it; a result without ``findings`` holds none.
    With ``ref``, a ref of that clone, the files in the tree do not count:
    ``ref`` holds the disposition files,
    and ``review_result`` looks at ``ref`` for the result.
    Raises WorkListError in any of the following cases:
    - when ``<waybill>/dispositions`` is missing, in the tree or at ``ref``,
    - when git cannot read ``ref``,
    - when a disposition file is no YAML or holds no list of ``entries``,
      naming the file,
    - when an open entry has no list ``owner`` or no ``finding``,
    - when the review's result cannot be looked up or read (see ``review_result``),
    - when the result is no JSON object, or its ``findings`` no list of findings
      with ``file``, ``line`` and ``finding``.
    """
    folder = waybill / DISPOSITIONS
    commit = None
    if ref is not None:
        commit = _git(waybill, ref, "rev-parse", "--verify", f"{ref}^{{commit}}")
    held = folder.is_dir() if commit is None else _has_folder(waybill, commit)
    if not held:
        at = "" if ref is None else f" at {ref}"
        msg = (
            "a fix order's work list reads the disposition files, "
            f"and {folder} is missing{at}"
        )
        raise WorkListError(msg)
    if commit is None:
        entries = _open_entries(folder, subject)
    else:
        entries = open_entries_at(waybill, commit, subject)
    if review is None:
        return WorkList(subject, None, False, "", [], folder, entries, ref)
    text, source = review_result(waybill, review, ref)
    findings = [] if text is None else _findings(text, source)
    return WorkList(
        subject, review, text is not None, source, findings, folder, entries, ref
    )


def open_entries_at(waybill: Path, rev: str, subject: str) -> list[Entry]:
    """
    Return the open entries that ``subject`` owns at the commit ``rev`` of the waybill.

    Reads ``dispositions/*.yml`` at ``rev`` of the clone ``waybill``,
    as ``work_list`` reads them from the tree,
    so a change to the files in the tree does not count.
    Returns no entry when ``rev`` holds no ``dispositions`` folder.
    Raises WorkListError naming ``rev`` when git cannot read it,
    and as ``work_list`` does for a file it cannot take,
    naming the file and the commit of ``rev``.
    """
    return [
        entry for entry, status in _owned_at(waybill, rev, subject) if status == OPEN
    ]


def owned_statuses_at(
    waybill: Path, rev: str, subject: str
) -> dict[tuple[str, str], str]:
    """
    Return the status of each entry that ``subject`` owns at the commit ``rev``.

    The key is the entry's file name and its finding, as ``Entry`` writes them;
    the value is its ``status`` as the file writes it.
    An entry whose ``owner`` is no list is nobody's.
    Returns an empty mapping, and raises, as ``open_entries_at`` does.
    """
    return {
        (entry.file, entry.finding): status
        for entry, status in _owned_at(waybill, rev, subject)
    }


def _owned_at(waybill: Path, rev: str, subject: str) -> list[tuple[Entry, str]]:
    """The entries that ``subject`` owns at ``rev``, each with its status."""
    if not _has_folder(waybill, rev):
        return []
    # `rev` may name a ref, whose first seven characters name nothing.
    commit = _git(waybill, rev, "rev-parse", f"{rev}^{{commit}}")
    folder = f"{commit}:{DISPOSITIONS}"
    listed = _git(waybill, rev, "ls-tree", "--name-only", folder).splitlines()
    owned = []
    for name in sorted(name for name in listed if name.endswith(".yml")):
        text = _git(waybill, rev, "show", f"{commit}:{DISPOSITIONS}/{name}")
        owned += _owned(name, f"{name} at {commit[:7]}", text, subject)
    return owned


def _has_folder(waybill: Path, rev: str) -> bool:
    """Whether ``rev`` holds the folder; raise when git cannot read ``rev``."""
    _git(waybill, rev, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    return _holds(waybill, rev, DISPOSITIONS)


def _holds(waybill: Path, rev: str, path: str) -> bool:
    """Whether the commit ``rev`` of ``waybill`` holds ``path``."""
    found = subprocess.run(  # noqa: S603
        ["git", "-C", str(waybill), "cat-file", "-e", f"{rev}:{path}"],  # noqa: S607
        check=False,
        capture_output=True,
    )
    return found.returncode == 0


def review_result(
    waybill: Path, review: str, ref: str | None = None
) -> tuple[str | None, str]:
    """
    Return the text of the result of ``review`` and where it was read.

    The result is ``results/<review>.json`` on the branch ``order/<review>``.
    The waybill's own tree holds it first: an order branch of a chain stacks
    on the review's branch and carries its result.
    With ``ref``, ``ref`` holds it first, and the file in the tree does not count.
    Otherwise the branch at ``origin`` holds it, and the lookup fetches the
    branch, so a clone that has not fetched it, as CI's, reads it all the same.
    Returns None for the text, and where it looked,
    when neither the first place nor the branch holds the file.
    Raises WorkListError naming the branch when git cannot ask ``origin``
    or fetch from it, as in a waybill that is no git clone.
    """
    name = f"{RESULTS}/{review}.json"
    own = waybill / name
    if ref is None:
        first = str(own)
        if own.is_file():
            return own.read_text(), first
    else:
        first = f"{own} at {ref}"
        if _holds(waybill, ref, name):
            return _git(waybill, ref, "show", f"{ref}:{name}"), first
    branch = f"{ORDER_BRANCH_PREFIX}{review}"
    listed = _git(waybill, branch, "ls-remote", "origin", f"refs/heads/{branch}")
    if not listed:
        return None, f"{first}, and the branch {branch} of origin, which does not exist"
    sha = listed.split()[0]
    _git(waybill, branch, "fetch", "--quiet", "origin", f"refs/heads/{branch}")
    on_branch = f"{name} on the branch {branch} of origin at {sha[:7]}"
    if not _holds(waybill, sha, name):
        return None, f"{first}, and {on_branch}"
    return _git(waybill, branch, "show", f"{sha}:{name}"), on_branch


def _git(waybill: Path, branch: str, *args: str) -> str:
    """Run git in ``waybill``; raise WorkListError naming ``branch`` on failure."""
    try:
        return subprocess.run(  # noqa: S603
            ["git", "-C", str(waybill), *args],  # noqa: S607
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except subprocess.CalledProcessError as error:
        msg = (
            f"cannot read the branch {branch} of origin in {waybill}: "
            f"git {' '.join(args)}: {error.stderr.strip()}"
        )
        raise WorkListError(msg) from error


def _findings(text: str, source: str) -> list[Finding]:
    """Return the findings of a review's result ``text``, read from ``source``."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        msg = f"the review result {source} is no JSON: {error}"
        raise WorkListError(msg) from error
    if not isinstance(data, dict):
        msg = f"the review result {source} is no JSON object"
        raise WorkListError(msg)
    findings = data.get("findings", [])
    if not isinstance(findings, list):
        msg = f"the review result {source} holds `findings` that are no list"
        raise WorkListError(msg)
    work = []
    for index, finding in enumerate(findings):
        if not isinstance(finding, dict) or not {"file", "line", "finding"} <= set(
            finding
        ):
            msg = (
                f"the review result {source} holds finding {index} "
                f"without `file`, `line` and `finding`: {finding!r}"
            )
            raise WorkListError(msg)
        work.append(
            Finding(
                index,
                str(finding["file"]),
                finding["line"],
                _one_line(finding["finding"]),
            )
        )
    return work


def _open_entries(folder: Path, subject: str) -> list[Entry]:
    """Return the open entries that ``subject`` owns, file by file in name order."""
    entries = []
    for path in sorted(folder.glob("*.yml")):
        owned = _owned(path.name, str(path), path.read_text(), subject)
        entries += [entry for entry, status in owned if status == OPEN]
    return entries


def _owned(name: str, source: str, text: str, subject: str) -> list[tuple[Entry, str]]:
    """
    Return the entries of the disposition file ``name`` that ``subject`` owns.

    Each comes with its status. ``source`` names the file in an error.
    Raises WorkListError when the file is no YAML or holds no list of ``entries``,
    and when an open entry has no list ``owner`` or no ``finding``.
    """
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        msg = f"the disposition file {source} is no YAML: {error}"
        raise WorkListError(msg) from error
    listed = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(listed, list):
        msg = f"the disposition file {source} holds no list of `entries`"
        raise WorkListError(msg)
    owned = []
    for entry in listed:
        if not isinstance(entry, dict):
            continue
        status = entry.get("status")
        owner = entry.get("owner")
        if status == OPEN and (not isinstance(owner, list) or "finding" not in entry):
            msg = (
                f"the disposition file {source} holds an open entry "
                f"without a list `owner` or a `finding`: {entry!r}"
            )
            raise WorkListError(msg)
        if not isinstance(owner, list) or subject not in owner:
            continue
        note = entry.get("note")
        found = Entry(
            name,
            str(entry.get("finding")),
            entry.get("at"),
            None if note is None else _one_line(note),
        )
        owned.append((found, str(status)))
    return owned


def _one_line(text: object) -> str:
    # A text on several lines would break the list item that renders it.
    return " ".join(str(text).split())
