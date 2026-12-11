"""The one approval of apply org and the writes it reads back (rulings 5, 7 of #96)."""

from __future__ import annotations

from pathlib import Path

import yaml

from pandoscope.org.approval import approve, summary
from pandoscope.org.orgsection import Board, OrgSection, ReleaseBot, Variable
from pandoscope.org.orgwrites import read_back, record_in_org_file
from pandoscope.org.records import Record

PLAN = [
    Record("my-org/my-app exists", "CHANGE", "would create", "present", "absent"),
    Record("my-org board", "CHANGE", "would create the board 'my-org'"),
    Record("my-org variables X", "CHANGE", "would set to 1", "1", "2"),
    Record(
        "my-org/my-app reconcile",
        "DELETE",
        "credentials: DRIFT my-app secret S outside the credential's scope",
    ),
    Record("my-org plan", "OK", "on plan free"),
]


def test_the_summary_counts_and_repeats_every_deletion() -> None:
    lines = [record.text for record in summary("my-org", PLAN)]

    assert lines[0] == "this plan makes 2 creations, 1 change and 1 deletion"
    assert lines[1] == (
        "deletes: DELETE   my-org/my-app reconcile: credentials: DRIFT my-app"
        " secret S outside the credential's scope"
    )
    assert len(lines) == 2


def test_with_deletions_the_owner_types_their_number() -> None:
    asked: list[str] = []

    def says(answer: str):  # type: ignore[no-untyped-def]
        def ask(prompt: str) -> str:
            asked.append(prompt)
            return answer

        return ask

    assert not approve(says("yes"), PLAN)
    assert approve(says("1"), PLAN)
    assert "Type 1 to approve" in asked[0]


def test_without_deletions_yes_approves() -> None:
    plan = [record for record in PLAN if record.state != "DELETE"]
    assert approve(lambda _: "yes", plan)
    assert not approve(lambda _: "y", plan)


def test_the_org_file_records_the_bot_and_the_board_keeping_its_comments(
    tmp_path: Path,
) -> None:
    path = tmp_path / "org.yml"
    path.write_text(
        "# the org's config\n"
        "org: my-org\n"
        "org_settings:\n"
        "  plan: free  # chosen at init\n"
        "  protection: merge-bot\n"
        "  board:\n"
        "    title: my-org\n"
        "  release_bot:\n"
        "    name: my-org-release-bot\n"
        "repos: []\n"
    )

    record_in_org_file(
        path,
        bot={"slug": "my-org-release-bot", "client_id": "Iv1.ab"},
        board_url="https://github.com/orgs/my-org/projects/3",
    )

    text = path.read_text()
    assert text.startswith("# the org's config\n")
    assert "plan: free  # chosen at init" in text
    section = yaml.safe_load(text)["org_settings"]
    assert section["release_bot"] == {
        "name": "my-org-release-bot",
        "slug": "my-org-release-bot",
        "client_id": "Iv1.ab",
    }
    assert section["board"]["url"] == "https://github.com/orgs/my-org/projects/3"


def test_a_write_the_forge_did_not_take_is_drift_not_done() -> None:
    section = OrgSection(
        "free",
        "merge-bot",
        Board("my-org"),
        ReleaseBot("b"),
        [Variable("A", "1"), Variable("B", "2")],
    )
    written = [
        Record("my-org variables A", "DONE", "set to 1"),
        Record("my-org variables B", "DONE", "set to 2"),
        Record("my-org secrets S", "DONE", "set from s"),
        Record("my-org board", "DONE", "created u", "u"),
    ]
    after = {
        "variables": {"A": "1", "B": "old", "PROJECT_BOARD_URL": "u"},
        "secrets": {},
    }

    states = [r.state for r in read_back("my-org", section, written, after)]

    assert states == ["DONE", "DRIFT", "DRIFT", "DONE"]
