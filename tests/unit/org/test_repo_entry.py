"""The repo-mode file: one repo entry with its owner, for a repository managed without an org file (#71)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.org.planfile import read_agent, read_entry, read_plan

ENTRY = """\
owner: someone
agent: helper-bot
approvers: [someone]
repo:
  name: lean
  kind: code
  purpose: A trial project.
"""


def entry_file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "pandoscope.yml"
    path.write_text(text)
    return path


def test_a_repo_mode_file_names_its_owner_and_one_stamped_repo(tmp_path: Path) -> None:
    owner, repo = read_entry(entry_file(tmp_path, ENTRY))

    assert owner == "someone"
    assert repo.name == "lean"
    assert repo.purpose == "A trial project."
    assert repo.private
    assert repo.answers["agentic_repo_owner"] == "someone"
    assert repo.answers["agentic_merge_approvers"] == "someone"
    assert repo.answers["agentic_project_kind"] == "code"


def test_the_entry_is_the_same_as_in_an_org_file(tmp_path: Path) -> None:
    """An org that adopts the project moves the entry over unchanged."""
    org_file = tmp_path / "org.yml"
    org_file.write_text(
        "org: someone\napprovers: [someone]\nrepos:\n"
        "  - name: lean\n    kind: code\n    purpose: A trial project.\n"
    )
    _, repo = read_entry(entry_file(tmp_path, ENTRY))
    assert read_plan(org_file, "someone") == [repo]


@pytest.mark.parametrize(
    ("text", "named"),
    [
        (ENTRY.replace("owner: someone", 'owner: "x$(id)"'), "owner"),
        (ENTRY.replace("approvers: [someone]", 'approvers: ["a b"]'), "approver"),
        (ENTRY.replace("approvers: [someone]", "approvers: []"), "approvers"),
        (ENTRY.replace("name: lean", 'name: "x$(id)"'), "repo name"),
        (ENTRY.replace("kind: code", "kind: library"), "library"),
        ("owner: someone\napprovers: [someone]\n", "repo"),
        (
            "owner: someone\napprovers: [someone]\nrepos:\n"
            "  - {name: lean, kind: code, purpose: p}\n",
            "org file",
        ),
    ],
)
def test_an_invalid_repo_mode_file_is_refused_naming_the_value(
    tmp_path: Path, text: str, named: str
) -> None:
    with pytest.raises(ValueError, match=named):
        read_entry(entry_file(tmp_path, text))


def test_a_file_names_the_agent_login_its_sessions_act_as(tmp_path: Path) -> None:
    assert read_agent(entry_file(tmp_path, ENTRY)) == "helper-bot"
    assert read_agent(entry_file(tmp_path, ENTRY.replace("agent: helper-bot\n", ""))) is None


def test_an_agent_that_is_no_login_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="agent"):
        read_agent(entry_file(tmp_path, ENTRY.replace("helper-bot", '"x$(id)"')))


@pytest.mark.parametrize(
    ("text", "named"),
    [
        (ENTRY.replace("  kind: code\n", ""), "kind"),
        (ENTRY.replace("  purpose: A trial project.\n", ""), "purpose"),
    ],
)
def test_a_repo_entry_without_a_required_field_is_refused_by_name(
    tmp_path: Path, text: str, named: str
) -> None:
    with pytest.raises(ValueError, match=f"repo='lean'.*{named}"):
        read_entry(entry_file(tmp_path, text))


@pytest.mark.xfail(strict=True, reason="finding 11: the file is read loosely")
@pytest.mark.parametrize(
    ("text", "named"),
    [
        (ENTRY + "repo:\n  name: other\n", "repo.*more than once"),
        (
            ENTRY.replace("  kind: code\n", "  kind: code\n  kind: docs\n"),
            "kind.*more than once",
        ),
        (ENTRY + "privat: false\n", "privat"),
        (ENTRY + "  privat: false\n", "privat"),
        (ENTRY + '  private: "false"\n', "private"),
        (ENTRY + "  direct_pushes: 1\n", "direct_pushes"),
        (
            ENTRY.replace(
                "repo:\n  name: lean\n  kind: code\n  purpose: A trial project.\n",
                "repo:\n  - {name: lean, kind: code, purpose: p}\n",
            ),
            "one entry, not a list",
        ),
    ],
)
def test_a_loosely_written_repo_mode_file_is_refused_naming_the_key(
    tmp_path: Path, text: str, named: str
) -> None:
    with pytest.raises(ValueError, match=named):
        read_entry(entry_file(tmp_path, text))


def test_a_boolean_private_is_read(tmp_path: Path) -> None:
    _, repo = read_entry(entry_file(tmp_path, ENTRY + "  private: false\n"))
    assert not repo.private
