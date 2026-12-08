"""
A stamp's own output stays out of the run's report (#96).

copier's file list and the template's tasks printed most of the 873 lines
of the second real run of ``apply org``.
"""

from __future__ import annotations

import os
import subprocess

import pytest

from pandoscope.org import orgverbs, verbs
from pandoscope.org.quietstamp import StampFailed, quiet, quiet_stamp, tail

SPINNER = (
    "\x1b[?25l◒  Downloading 9 sources…\x1b[1G\x1b[J◐  Downloaded 9 of 9 sources\n"
)


def noisy(
    directory: str,
    data: dict[str, str] | None = None,
    *,
    defaults: bool = False,
    vcs_ref: str | None = None,
) -> None:
    """A stamp that writes as copier and its tasks do: to both descriptors."""
    os.write(1, b"\x1b[32m    create\x1b[0m  CLAUDE.md\n")
    os.write(2, SPINNER.encode())
    task = ["sh", "-c", "echo task one; echo task two >&2"]
    subprocess.run(task, check=True)  # noqa: S603 - a task's own output


def test_a_stamp_s_output_reaches_neither_stdout_nor_stderr(
    capfd: pytest.CaptureFixture[str],
) -> None:
    quiet(noisy)("dir", {}, defaults=True, vcs_ref="abc")

    out, err = capfd.readouterr()
    assert (out, err) == ("", "")


def test_output_after_the_stamp_reaches_the_terminal_again(
    capfd: pytest.CaptureFixture[str],
) -> None:
    quiet(noisy)("dir")
    os.write(1, b"DONE     o/lean first commit: stamped\n")

    assert capfd.readouterr().out == "DONE     o/lean first commit: stamped\n"


def test_a_failed_stamp_raises_its_error_with_its_output_s_tail(
    capfd: pytest.CaptureFixture[str],
) -> None:
    def failing(
        directory: str,
        data: dict[str, str] | None = None,
        *,
        defaults: bool = False,
        vcs_ref: str | None = None,
    ) -> None:
        for number in range(30):
            os.write(1, f"line {number}\n".encode())
        os.write(2, SPINNER.encode())
        msg = "task 2 of 5 exited 1"
        raise RuntimeError(msg)

    with pytest.raises(StampFailed) as error:
        quiet(failing)("stamps/lean")

    text = str(error.value)
    assert text.startswith("the stamp of stamps/lean failed: task 2 of 5 exited 1\n")
    assert "  line 29\n" in text
    assert text.endswith("  ◐  Downloaded 9 of 9 sources")
    assert "line 10\n" not in text
    assert "\x1b" not in text
    assert capfd.readouterr() == ("", "")


def test_the_tail_keeps_a_redrawn_line_s_last_drawing_and_drops_escapes() -> None:
    assert tail(f"first\n\n{SPINNER}a\rb\n", 2) == ["◐  Downloaded 9 of 9 sources", "b"]


def test_apply_org_and_apply_repo_stamp_quietly() -> None:
    for run in (orgverbs.run_apply_org, verbs.run_apply_repo):
        assert run.__kwdefaults__ is not None
        assert run.__kwdefaults__["stamp_with"] is quiet_stamp
