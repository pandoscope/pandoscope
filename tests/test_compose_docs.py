"""
What the compose page and the source say about the tool gate holds.

Neither states an enforcement that is not built (pandoscope#148, pandoscope#150).
"""

import inspect
from collections.abc import Callable
from pathlib import Path

import pytest

from pandoscope.reinset import compose, subagents

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "docs" / "compose.md"
SOURCE = ROOT / "src"
SECTION = "### The role's subagent types"


def subagent_section() -> str:
    """Return the subagent types section on one line, up to the next heading."""
    text = COMPOSE.read_text()
    start = text.index(SECTION) + len(SECTION)
    end = text.find("\n#", start)
    return " ".join((text[start:] if end == -1 else text[start:end]).split())


def module_docstring() -> str:
    """Return the docstring of the subagents module on one line."""
    return " ".join((subagents.__doc__ or "").split())


def gate_comment() -> str:
    """
    Return the comment above the line that builds the gate data, on one line.

    Raises:
        ValueError: the composer has no line that builds the gate data.

    """
    lines = [line.strip() for line in inspect.getsource(compose).splitlines()]
    index = next(
        (i for i, line in enumerate(lines) if line.startswith("gate = {")), None
    )
    if index is None:
        msg = f"{compose.__file__} has no line that starts with 'gate = {{'"
        raise ValueError(msg)
    comment: list[str] = []
    for line in reversed(lines[:index]):
        if not line.startswith("#"):
            break
        comment.insert(0, line.removeprefix("#").strip())
    return " ".join(comment)


def test_the_subagent_section_claims_no_denial_of_an_unlisted_type() -> None:
    assert "the tool gate denies" not in subagent_section()


@pytest.mark.xfail(strict=True)
def test_no_source_line_states_the_denial_as_built() -> None:
    stating = [
        f"{path.relative_to(ROOT)}:{number}"
        for path in sorted(SOURCE.rglob("*.py"))
        for number, line in enumerate(path.read_text().splitlines(), start=1)
        if "denies an Agent call" in line
    ]
    assert stating == []


@pytest.mark.xfail(strict=True)
def test_the_subagent_section_says_that_the_gate_reads_the_list() -> None:
    assert "does not read the list" not in subagent_section()


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize(
    "place",
    [subagent_section, module_docstring, gate_comment],
    ids=["compose page", "subagents docstring", "compose comment"],
)
def test_each_place_says_what_the_tool_gate_does_with_the_list(
    place: Callable[[], str],
) -> None:
    text = place()
    assert "renders the list into the gate data" in text
    assert "environment's tool gate reads it there" in text
    assert "tool gate does with an unlisted type is the environment's choice" in text
    assert "By default the tool gate records a call of a type that it does not" in text
