"""
The snapshot commit's message holds nothing of the owner's machine (#96).

The second real run's first snapshots were not committed: the template's own
commit hook refused a message that carried the records' texts, local paths
among them, and the failure printed the whole hook output and the message.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from pandoscope.org.apply import snapshot_message
from pandoscope.org.records import Record

from .orgfake import OrgForge
from .test_apply_org import apply, ready
from .test_status_org import fresh

SECRETS = "/home/owner/src/my-org-meta/.secrets"
KEY = "/home/owner/.ssh/my-bot-signing.pub"


def test_the_message_counts_the_records_and_names_their_subjects_never_a_path() -> None:
    records = [
        Record("my-org release bot", "DONE", f"created the app, its key in {SECRETS}"),
        Record("my-org/my-app reconcile", "DONE", "settings: FIXED has_wiki"),
        Record("my-org/my-app reconcile", "DONE", f"secret read from {SECRETS}/X"),
        Record("my-org/my-app check", "MISSING", f"signing key {KEY}"),
    ]

    message = snapshot_message("my-org after apply org of config bootstrap", records)

    assert SECRETS not in message
    assert KEY not in message
    assert "/home/" not in message
    assert message.splitlines() == [
        "chore(snapshot): my-org after apply org of config bootstrap",
        "",
        "3 DONE, 1 MISSING",
        "",
        "  DONE my-org release bot",
        "  DONE my-org/my-app reconcile",
        "  MISSING my-org/my-app check",
    ]


def test_without_records_the_message_is_its_subject() -> None:
    assert (
        snapshot_message("o/lean after apply", [])
        == "chore(snapshot): o/lean after apply\n"
    )


HOOK_OUTPUT = (
    "command failed (exit 1) in cwd=/tmp/stamps/meta: git -c include.path="
    f"{SECRETS}/agent.gitconfig commit -S -m chore(snapshot): o after apply\n"
    "stdout: commitlint.....................................................Passed\n"
    "no blocklisted string in the commit message..............................Failed\n"
    "- hook id: push-blocklist-msg\n"
    "- exit code: 1\n"
    "\n"
    "  .git/COMMIT_EDITMSG\n"
    "stderr: "
)


class HookedForge(OrgForge):
    """A forge whose snapshot commit the stamp's commit hook refuses."""

    def __call__(self, cmd: Sequence[str], cwd: Path | None = None) -> str:
        if (
            cmd[0] == "git"
            and "commit" in cmd
            and any(arg.startswith("chore(snapshot)") for arg in cmd)
        ):
            raise RuntimeError(HOOK_OUTPUT)
        return super().__call__(cmd, cwd)


def test_a_refused_snapshot_commit_says_which_hook_in_a_line_and_how_to_finish(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, _ = fresh(tmp_path)
    forge = HookedForge()
    ready(meta)

    code, lines = apply(meta, forge, capsys)

    assert code == 1
    failed = [line for line in lines if line.startswith("FAILED   o/meta snapshot")]
    assert failed == [
        "FAILED   o/meta snapshot: the first snapshots are not committed:"
        " no blocklisted string in the commit message (hook push-blocklist-msg)"
        " failed"
    ]
    after = lines[lines.index(failed[0]) + 1]
    assert after.startswith("o: next: the config lives in https://github.com/o/meta")
    assert after.endswith(
        "apply org from that clone's main, which finishes the bootstrap and commits"
        " the first snapshots"
    )
    assert not any("COMMIT_EDITMSG" in line or "include.path" in line for line in lines)
