"""Examples and test data use names the user plainly chooses, never a real project's."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Spelled in parts, so this file does not carry the name it bans.
REAL_PROJECT = "".join(["place", "holder"])


def test_no_tracked_file_names_the_real_project() -> None:
    listed = subprocess.run(
        ["git", "ls-files", "-z"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    paths = [path for path in listed.stdout.decode().split("\0") if path]
    naming = [
        path
        for path in paths
        if (ROOT / path).is_file()
        and REAL_PROJECT in (ROOT / path).read_bytes().decode(errors="replace").lower()
    ]
    assert naming == []
