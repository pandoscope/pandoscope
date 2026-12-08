"""
A stamp whose own output is kept out of the run's report (#96).

copier prints every file it writes, and the template's tasks (the skills
installer with its spinner and colour codes, ``doctor``, ``prek install``)
print to the same terminal: in the second real run of ``apply org`` that was
most of its 873 lines. ``apply`` reports each stamp in one line of its own,
so here the stamp's output, copier's and its tasks', is captured at the file
descriptors and dropped; on a failure its tail goes with the error.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager

from pandoscope.org.seed import Stamp
from pandoscope.stamp import stamp

# How many lines of a failed stamp's output go with its error.
TAIL = 20
# Moves the cursor to a column: a spinner's redraw, read as a new line.
TO_COLUMN = re.compile(r"\x1b\[\d*G")
# Any other escape sequence: colours, cursor and screen control.
ESCAPE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class StampFailed(RuntimeError):
    """A stamp raised; the message holds its error, then its output's tail."""


def quiet(inner: Stamp = stamp) -> Stamp:
    """
    Return ``inner`` with its output captured: nothing reaches the terminal.

    The returned stamp raises StampFailed, naming ``inner``'s error and the
    last ``TAIL`` lines of its output, for whatever ``inner`` raises.
    """

    def stamp_quietly(
        directory: str,
        data: dict[str, str] | None = None,
        *,
        defaults: bool = False,
        vcs_ref: str | None = None,
    ) -> None:
        with tempfile.TemporaryFile() as output:
            try:
                with _captured(output.fileno()):
                    inner(directory, data, defaults=defaults, vcs_ref=vcs_ref)
            except Exception as error:
                output.seek(0)
                lines = tail(output.read().decode(errors="replace"))
                shown = "\n".join(f"  {line}" for line in lines)
                msg = (
                    f"the stamp of {directory} failed: {error}\n"
                    f"its output ends:\n{shown}"
                )
                raise StampFailed(msg) from error

    return stamp_quietly


def tail(output: str, count: int = TAIL) -> list[str]:
    """
    Return the last ``count`` lines of ``output`` as a terminal would leave them.

    Escape sequences are dropped; of a line redrawn in place (a carriage
    return, a move to a column) only its last drawing is kept; blank lines go.
    """
    text = TO_COLUMN.sub("\r", output)
    text = ESCAPE.sub("", text)
    rows = [row.split("\r")[-1].rstrip() for row in text.split("\n")]
    return [row for row in rows if row.strip()][-count:]


@contextmanager
def _captured(target: int) -> Iterator[None]:
    """Send file descriptors 1 and 2 to ``target`` until the block ends."""
    sys.stdout.flush()
    sys.stderr.flush()
    saved = [os.dup(1), os.dup(2)]
    try:
        os.dup2(target, 1)
        os.dup2(target, 2)
        yield
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        os.dup2(saved[0], 1)
        os.dup2(saved[1], 2)
        for fd in saved:
            os.close(fd)


# The stamp ``apply org`` and ``apply repo`` run: the template's, captured.
quiet_stamp = quiet()
