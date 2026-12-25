"""The org commands' docs: a short README section and the pages under docs/org/."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
ORG_DOCS = ROOT / "docs" / "org"

ORG_SECTION = "## Managing an org on GitHub"
ORG_COMMANDS = [
    "pandoscope init org",
    "pandoscope status org",
    "pandoscope apply org",
    "pandoscope init repo",
    "pandoscope status repo",
    "pandoscope apply repo",
    "pandoscope status snapshot",
]


def readme_org_section() -> list[str]:
    """
    Return the lines of the README's org section, its heading excluded.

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
    assert "(docs/org/README.md)" in text
    assert "(docs/org/commands/README.md)" in text


def test_the_org_commands_are_listed_once_in_the_overview_not_in_the_readme() -> None:
    readme = README.read_text()
    overview = OVERVIEW.read_text().splitlines()
    for command in ORG_COMMANDS:
        assert f"`{command}" not in readme, f"README.md names {command!r}"
        lines_naming = [line for line in overview if f"[`{command} " in line]
        assert len(lines_naming) == 1, f"{command!r} on {len(lines_naming)} lines"


def test_readme_holds_no_org_command_section() -> None:
    headings = re.findall(r"^#+ .*$", README.read_text(), flags=re.MULTILINE)
    for command in ORG_COMMANDS:
        assert not [heading for heading in headings if command in heading]


GUIDE = ORG_DOCS / "README.md"
COMMANDS = ORG_DOCS / "commands"
OVERVIEW = COMMANDS / "README.md"
COMMAND_PAGES = sorted(page for page in COMMANDS.glob("*.md") if page != OVERVIEW)
OUTPUT = ORG_DOCS / "output.md"
PAGES = [GUIDE, OVERVIEW, *COMMAND_PAGES, OUTPUT]
RECORD_STATES = [
    "OK",
    "DONE",
    "NOTE",
    "INFO",
    "UNREAD",
    "CHANGE",
    "DELETE",
    "DRIFT",
    "MISSING",
    "MANUAL",
    "FAILED",
    "SKIPPED",
    "APPROVAL",
]
GRADES = ["verified", "not verified", "as of the snapshot", "unknown"]
JSON_FIELDS = ["what", "state", "text", "desired", "observed", "grade", "who"]


def test_the_guide_links_the_reference_and_the_output_page() -> None:
    guide = GUIDE.read_text()
    assert "(commands/README.md)" in guide
    assert "(output.md)" in guide


def test_every_command_has_a_page_of_its_own() -> None:
    titles = [page.read_text().splitlines()[0] for page in COMMAND_PAGES]
    for command in ORG_COMMANDS:
        pages = [title for title in titles if title.startswith(f"# `{command} ")]
        assert len(pages) == 1, f"{command!r} is the title of {len(pages)} pages"
    assert len(COMMAND_PAGES) == len(ORG_COMMANDS)


def test_the_overview_links_every_command_page_on_one_line() -> None:
    overview = OVERVIEW.read_text().splitlines()
    for page in COMMAND_PAGES:
        lines_linking = [line for line in overview if f"]({page.name})" in line]
        assert len(lines_linking) == 1, f"{page.name} on {len(lines_linking)} lines"


def test_the_output_page_states_what_status_and_apply_share() -> None:
    output = OUTPUT.read_text()
    for state in RECORD_STATES:
        assert f"`{state}`" in output, state
    for grade in GRADES:
        assert f"`{grade}`" in output, grade
    for code in range(4):
        assert re.search(rf"^\| {code} \|", output, flags=re.MULTILINE), code
    for field in JSON_FIELDS:
        assert f"`{field}`" in output, field


def test_only_the_output_page_lists_the_exit_codes() -> None:
    for page in [GUIDE, OVERVIEW, *COMMAND_PAGES]:
        assert not re.search(r"^\| [0-3] \|", page.read_text(), flags=re.MULTILINE)


def test_every_relative_link_of_the_org_pages_resolves() -> None:
    for page in PAGES:
        for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", page.read_text()):
            if "://" in target:
                continue
            assert (page.parent / target).exists(), f"{page}: {target}"


# A ticket or pull request reference, as #12 or owner/repo#12,
# and the words that bring rulings and review findings along.
REFERENCE_PATTERNS = [
    r"(?<![\w/(])#\d+",
    r"[\w.-]+/[\w.-]+#\d+",
    r"\bruling",
    r"\bfinding",
    r"\bround\b",
    r"\btrial of\b",
]


def test_the_org_docs_carry_no_ticket_ruling_or_finding() -> None:
    texts = {str(page.relative_to(ORG_DOCS)): page.read_text() for page in PAGES}
    texts["README.md, org section"] = "\n".join(readme_org_section())
    for name, text in texts.items():
        for pattern in REFERENCE_PATTERNS:
            hits = re.findall(pattern, text, flags=re.IGNORECASE)
            assert hits == [], f"{name}: {hits}"


def test_init_org_s_page_names_every_key_plan_and_protection_of_the_org_section() -> (
    None
):
    from pandoscope.org.orgsection import FORGE_PLANS, PROTECTIONS, SECTION_KEYS

    page = (COMMANDS / "init-org.md").read_text()
    for word in (*SECTION_KEYS, *FORGE_PLANS, *PROTECTIONS):
        assert f"`{word}`" in page, word


def test_the_org_pages_name_the_scopes_each_command_checks() -> None:
    from pandoscope.org.account import APPLY_SCOPES, INIT_SCOPES, STATUS_SCOPES

    for page, scopes in (
        ("init-org.md", INIT_SCOPES),
        ("status-org.md", STATUS_SCOPES),
        ("apply-org.md", APPLY_SCOPES),
    ):
        text = (COMMANDS / page).read_text()
        for scope in scopes:
            assert f"`{scope}`" in text, (page, scope)


def flow_step(number: int) -> str:
    """
    Return one step of the guide's flow, its lines joined by spaces.

    Args:
        number: The step's number in the list of the section "The flow".

    Returns:
        The step from its number up to the next step or blank line.

    Raises:
        AssertionError: the flow has no step of this number.

    """
    flow = GUIDE.read_text().split("\n## The flow\n", 1)[1]
    step = re.search(rf"^{number}\. .*\n(?:   .*\n)*", flow, flags=re.MULTILINE)
    assert step, f"the flow has no step {number}"
    return " ".join(line.strip() for line in step.group(0).splitlines())


@pytest.mark.xfail(strict=True, reason="red: #160")
def test_the_flow_says_what_the_config_pull_request_owes_the_ticket_gate() -> None:
    step = flow_step(2)
    assert "open the config pull request" in step
    assert "The branch follows the config repository's branch pattern" in step
    assert (
        "the pull request's body references its ticket with one of that"
        " repository's keywords"
    ) in step
    assert "`.github/reference-keywords.json`" in step
