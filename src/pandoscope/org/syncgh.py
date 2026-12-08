"""
The reconcilers' reads and writes on the forge, through ``gh``.

A refused read is not drift and asks nobody to act: it makes the run
not verified (``syncreport``, UNREAD). Its line says why, so the forge's
reason is kept: ``gh``'s stderr, each line without its ``gh:`` prefix,
the lines joined by ``; ``.
A secret's material is only ever read by ``gh`` from its file, on stdin
(``secret_set``): never on a command line, never in a line of a report.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pandoscope.org.forge import CommandNotFound, Run
from pandoscope.org.syncreport import Report

EXIT = re.compile(r"\(exit (\d+)\)")
# Sets a secret from the file "$2" through stdin; "$1" is its name,
# the rest the target and its visibility. Only the file's path is an argument.
SECRET_SET = 'exec gh secret set "$1" "${@:3}" < "$2"'  # noqa: S105 - no value


@dataclass(frozen=True)
class Answer:
    """A read: its data, or the forge's reason when it was refused (``data`` None)."""

    data: Any
    reason: str | None = None


def reason_of(error: RuntimeError) -> str:
    """
    Return the forge's reason in a failed ``gh`` command's ``error``.

    ``forge.run`` puts ``gh``'s stderr after ``stderr:``; without any,
    the reason says that ``gh api`` gave none, with its exit code.
    """
    text = str(error)
    _, found, rest = text.partition("stderr:")
    lines = [line.strip().removeprefix("gh: ").strip() for line in rest.splitlines()]
    lines = [line for line in lines if line] if found else []
    if lines:
        return "; ".join(lines)
    code = EXIT.search(text)
    return f"gh api exited {code.group(1) if code else 1} and gave no reason"


def try_read(
    run: Run, path: str, key: str | None = None, *, pages: bool = True
) -> Answer:
    """
    Read ``path`` with ``gh api``; return its data, or the reason it was refused.

    ``pages`` reads every page (``--paginate --slurp``) and joins them: the
    items of each page's ``key``, or the pages' items without one.
    Raises CommandNotFound when ``gh`` is not installed.
    """
    cmd = ["gh", "api", path]
    if pages:
        cmd += ["--paginate", "--slurp"]
    try:
        out = run(cmd, None)
    except CommandNotFound:
        raise
    except RuntimeError as error:
        return Answer(None, reason_of(error))
    data = json.loads(out) if out.strip() else ([] if pages else {})
    if not pages:
        return Answer(data)
    items: list[Any] = []
    for page in data:
        if key:
            items += page.get(key) or []
        else:
            items += page
    return Answer(items)


def read(
    report: Report,
    run: Run,
    what: str,
    path: str,
    key: str | None = None,
    *,
    pages: bool = True,
) -> Any:
    """
    Return what ``try_read`` reads; None after an UNREAD line when it was refused.

    The line is ``<what> (<path>): <reason>``.
    """
    answer = try_read(run, path, key, pages=pages)
    if answer.reason is not None:
        report.unreadable(f"{what} ({path}): {answer.reason}")
        return None
    return answer.data


def api(run: Run, method: str, path: str, *fields: str) -> Callable[[], object]:
    """Return the write ``gh api -X <method> <path> <fields...>``, to run later."""
    return lambda: run(["gh", "api", "-X", method, path, *fields, "--silent"], None)


def api_body(
    run: Run, method: str, path: str, body: dict[str, Any]
) -> Callable[[], object]:
    """Return the write of ``body`` as JSON to ``path``, to run later."""

    def write() -> object:
        with tempfile.TemporaryDirectory(prefix="pandoscope-sync-") as scratch:
            file = Path(scratch) / "body.json"
            file.write_text(json.dumps(body))
            cmd = ["gh", "api", "-X", method, path, "--input", str(file), "--silent"]
            return run(cmd, None)

    return write


def secret_set(run: Run, name: str, file: Path, *target: str) -> Callable[[], object]:
    """
    Return the write of secret ``name`` from ``file`` on ``target``, to run later.

    ``target`` is ``--org ORG`` with its visibility, or ``--repo ORG/REPO``.
    ``gh`` reads the material from ``file`` on stdin.
    """
    cmd = ["bash", "-c", SECRET_SET, "gh-secret-set", name, str(file), *target]
    return lambda: run(cmd, None)


def gh(run: Run, *args: str) -> Callable[[], object]:
    """Return the ``gh`` command ``args``, to run later."""
    return lambda: run(["gh", *args], None)
