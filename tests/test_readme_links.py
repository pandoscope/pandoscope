"""Every relative link in README.md leads to a file of the repository."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELATIVE_LINK = re.compile(r"\]\((?!https?://|mailto:|#)([^)#\s]+)")


def test_every_relative_link_in_the_readme_leads_to_a_file() -> None:
    targets = RELATIVE_LINK.findall((ROOT / "README.md").read_text())
    assert targets, "README.md has no relative link"
    missing = [target for target in targets if not (ROOT / target).exists()]
    assert not missing, f"README.md links files that do not exist: {missing}"
