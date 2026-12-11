"""The compose page states no enforcement that is not built (pandoscope#148)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "docs" / "compose.md"
SECTION = "### The role's subagent types"


def subagent_section() -> str:
    """Return the subagent types section on one line, up to the next heading."""
    text = COMPOSE.read_text()
    start = text.index(SECTION) + len(SECTION)
    end = text.find("\n#", start)
    return " ".join((text[start:] if end == -1 else text[start:end]).split())


@pytest.mark.xfail(strict=True, reason="red: pandoscope#148")
def test_the_subagent_section_claims_no_denial_of_an_unlisted_type() -> None:
    assert "the tool gate denies" not in subagent_section()


@pytest.mark.xfail(strict=True, reason="red: pandoscope#148")
def test_the_subagent_section_hands_the_denial_to_the_tool_gate_in_meta() -> None:
    # The page names no ticket (test_implement), so it names the place:
    # meta's tool gate, which pandoscope/meta#251 builds.
    section = subagent_section()
    assert "renders the list into the gate data" in section
    assert "tool gate of pandoscope/meta" in section
    assert "does not read the list yet" in section
