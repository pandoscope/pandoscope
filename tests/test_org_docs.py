"""The org commands' docs: a short README section and the pages under docs/org/."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
ORG_DOCS = ROOT / "docs" / "org"

ORG_SECTION = "## Managing an org on GitHub"
ORG_COMMANDS = [
    "pandoscope org init",
    "pandoscope org sync",
    "pandoscope init repo",
    "pandoscope status repo",
    "pandoscope apply repo",
]


def readme_org_section() -> list[str]:
    """Return the lines of the README's org section, its heading excluded.

    Returns:
        The lines from the heading up to the next `## ` heading or the end.

    Raises:
        AssertionError: README.md has no org section.
    """
    lines = README.read_text().splitlines()
    assert ORG_SECTION in lines, f"README.md has no section {ORG_SECTION!r}"
    start = lines.index(ORG_SECTION) + 1
    section = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        section.append(line)
    return section


def test_readme_keeps_one_short_org_section_that_links_the_guide() -> None:
    section = readme_org_section()
    text = "\n".join(section)
    non_blank = [line for line in section if line.strip()]
    assert len(non_blank) <= 12, f"the org section has {len(non_blank)} lines"
    for command in ORG_COMMANDS:
        lines_naming = [line for line in section if f"`{command}" in line]
        assert len(lines_naming) == 1, f"{command!r} on {len(lines_naming)} lines"
    assert "(docs/org/README.md)" in text


def test_readme_holds_no_org_command_section() -> None:
    headings = re.findall(r"^#+ .*$", README.read_text(), flags=re.MULTILINE)
    for command in ORG_COMMANDS:
        assert not [heading for heading in headings if command in heading]
