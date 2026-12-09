"""
No tracked file names a skill that the role profiles have stopped installing.

pandoscope#119 moved the profiles from one handoff skill
to handoff-finishing and handoff-persisting.
The retired name is assembled from parts below,
so this file does not name it either.
"""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RETIRED = ("handing" + "-off",)


def tracked_files() -> list[Path]:
    """
    List the files that git tracks in this checkout.

    Returns:
        Each tracked file as an absolute path.

    Raises:
        subprocess.CalledProcessError: git fails, for one outside a checkout.

    """
    listing = subprocess.run(
        ["git", "ls-files", "-z"],  # noqa: S607 - git from the PATH, as in CI
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [ROOT / name for name in listing.split("\0") if name]


@pytest.mark.xfail(strict=True, reason="red: pandoscope#119")
def test_no_tracked_file_names_a_retired_skill() -> None:
    naming = []
    for path in tracked_files():
        if not path.is_file():
            continue
        text = path.read_bytes().decode("utf-8", errors="ignore").lower()
        for name in RETIRED:
            if name in text:
                naming.append(f"{path.relative_to(ROOT)} names {name}")
    assert naming == []
