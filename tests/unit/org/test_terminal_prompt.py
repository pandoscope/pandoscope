"""
The prompt reaches the terminal before the answer is read (#96).

The second real run of ``apply org`` was piped through ``tee``: stdout was
block-buffered, the prompt went to stderr unbuffered, and the plan still in
stdout's buffer landed below the prompt, so the question seemed never asked.
"""

from __future__ import annotations

import io
import sys

import pytest

from pandoscope.org import orgverbs
from pandoscope.org.verbs import terminal_ask, terminal_confirm


class Screen:
    """What has reached the terminal, in order, through both streams."""

    def __init__(self) -> None:
        self.text = ""


class Buffered(io.StringIO):
    """A stream that reaches the screen only when flushed, as a pipe's stdout."""

    def __init__(self, screen: Screen) -> None:
        super().__init__()
        self.screen = screen
        self.pending = ""

    def write(self, text: str) -> int:
        self.pending += text
        return len(text)

    def flush(self) -> None:
        self.screen.text += self.pending
        self.pending = ""

    def isatty(self) -> bool:
        return False


class Typed:
    """A standard input that is a TTY; it records the screen when it is read."""

    def __init__(self, screen: Screen, answer: str) -> None:
        self.screen = screen
        self.answer = answer
        self.seen: list[str] = []

    def isatty(self) -> bool:
        return True

    def readline(self) -> str:
        self.seen.append(self.screen.text)
        return self.answer


def terminal(monkeypatch: pytest.MonkeyPatch) -> tuple[Screen, Typed]:
    """
    Put a piped stdout and stderr and a typing stdin in place; return them.

    Called in the test's body: pytest's capture puts its own streams back
    after a fixture's setup.
    """
    shown = Screen()
    typed = Typed(shown, "yes\n")
    monkeypatch.setattr(sys, "stdout", Buffered(shown))
    monkeypatch.setattr(sys, "stderr", Buffered(shown))
    monkeypatch.setattr(sys, "stdin", typed)
    return shown, typed


def test_the_report_and_then_the_prompt_are_on_the_screen_before_the_answer_is_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`apply org` and `apply repo` ask through it; `init org` and `init repo` too."""
    _, typed = terminal(monkeypatch)
    ask = terminal_ask()
    assert ask is not None
    print("summary: this plan makes 1 creation")

    answer = ask("Apply this plan to live? Type yes to approve: ")

    assert answer == "yes"
    assert typed.seen == [
        "summary: this plan makes 1 creation\n"
        "Apply this plan to live? Type yes to approve: "
    ]


def test_the_confirmation_of_init_and_apply_repo_shows_its_prompt_last(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, typed = terminal(monkeypatch)
    confirm = terminal_confirm("Write this entry? Type yes to write: ")
    assert confirm is not None
    print("the screen's last line")

    assert confirm()

    assert typed.seen == [
        "the screen's last line\nWrite this entry? Type yes to write: "
    ]


def test_the_release_bot_s_steps_are_on_the_screen_before_the_address_is_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shown, _ = terminal(monkeypatch)
    seen: list[str] = []

    def getpass(prompt: str) -> str:
        seen.append(shown.text)
        return "https://github.com/..."

    monkeypatch.setattr("getpass.getpass", getpass)
    print("GitHub then opens an address: paste it here")

    orgverbs._paste("Paste the address: ")

    assert seen == ["GitHub then opens an address: paste it here\n"]
