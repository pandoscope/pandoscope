"""The release bot's permissions on GitHub against those org.yml names (#181)."""

from __future__ import annotations

import pytest

from pandoscope.org.apppermissions import setting
from pandoscope.org.botperms import Gap, gap_block, gaps, held_by, report

from .orgfake import OrgForge

WANTED = {"contents": "write", "issues": "write", "metadata": "read"}
BLOCK = """\
the release bot o-release-bot lacks permissions org.yml names; no API sets them, \
so a person sets them:
  Issues: Read and write (Repository permissions; now Read-only)
  Projects: Read and write (Organization permissions; now No access)
set each at https://github.com/organizations/o/settings/apps/o-release-bot/permissions \
and save;
then an owner of o accepts the new permissions on the app's installation at \
https://github.com/organizations/o/settings/installations;
apply org checks again on its next run."""


def test_the_settings_page_shows_a_permission_by_label_level_and_section() -> None:
    assert setting("issues", "write") == (
        "Issues: Read and write (Repository permissions)"
    )
    assert setting("organization_projects", "read") == (
        "Projects: Read-only (Organization permissions)"
    )


@pytest.mark.parametrize(
    ("held", "found"),
    [
        (WANTED, []),
        ({**WANTED, "issues": "admin"}, []),
        ({**WANTED, "actions": "read"}, []),
        ({**WANTED, "issues": "read"}, [Gap("issues", "write", "read")]),
        (
            {"metadata": "read"},
            [Gap("contents", "write", None), Gap("issues", "write", None)],
        ),
    ],
    ids=["equal", "admin-holds-write", "more-than-named", "below", "missing"],
)
def test_a_gap_is_a_permission_missing_or_below_its_level(
    held: dict[str, str], found: list[Gap]
) -> None:
    assert gaps(WANTED, held) == found


def test_the_block_names_each_level_to_set_and_both_links() -> None:
    found = [
        Gap("issues", "write", "read"),
        Gap("organization_projects", "write", None),
    ]

    assert gap_block("o", "o-release-bot", found) == BLOCK


def test_the_app_s_permissions_are_read_from_the_forge() -> None:
    forge = OrgForge()
    forge.app_permissions["o-release-bot"] = WANTED

    assert held_by("o-release-bot", forge) == WANTED
    assert ("gh", "api", "apps/o-release-bot") in forge.calls


def test_an_answer_without_permissions_is_refused() -> None:
    def answer(cmd: object, cwd: object) -> str:
        return '{"slug": "o-release-bot"}'

    with pytest.raises(ValueError, match="o-release-bot"):
        held_by("o-release-bot", answer)


def test_an_app_that_holds_everything_needs_no_word() -> None:
    forge = OrgForge()
    forge.app_permissions["o-release-bot"] = {**WANTED, "actions": "read"}

    assert report("o", "o-release-bot", WANTED, forge) is None


def test_an_app_that_lacks_issues_write_gets_the_block() -> None:
    forge = OrgForge()
    forge.app_permissions["o-release-bot"] = {**WANTED, "issues": "read"}

    said = report("o", "o-release-bot", WANTED, forge)

    assert said is not None
    assert said.splitlines()[1] == (
        "  Issues: Read and write (Repository permissions; now Read-only)"
    )
    assert "settings/apps/o-release-bot/permissions" in said


def test_an_app_the_forge_does_not_answer_for_is_said_unchecked() -> None:
    forge = OrgForge()

    said = report("o", "o-release-bot", WANTED, forge)

    assert said is not None
    assert said.startswith(
        "could not check the permissions of the release bot o-release-bot"
        " against org.yml: command failed (exit 1): gh api apps/o-release-bot"
    )
    assert said.endswith("apply org checks again on its next run.")


@pytest.mark.xfail(strict=True, reason="red: #183")
@pytest.mark.parametrize(
    "answer",
    ["", "not json\n", '{"slug": "o-release-bot"}\n', "[]\n"],
    ids=["empty", "not-json", "no-perms", "no-object"],
)
def test_an_answer_that_names_no_permissions_is_said_unchecked(answer: str) -> None:
    def run(cmd: object, cwd: object) -> str:
        return answer

    said = report("o", "o-release-bot", WANTED, run)

    assert said is not None
    assert said.startswith(
        "could not check the permissions of the release bot o-release-bot"
        " against org.yml: "
    )
    assert said.endswith("apply org checks again on its next run.")
    assert "\n" not in said


@pytest.mark.xfail(strict=True, reason="red: #183")
def test_the_block_prints_a_name_it_has_no_label_for_as_it_stands() -> None:
    said = gap_block("o", "o-release-bot", [Gap("dependabot_secrets", "read", None)])

    assert said.splitlines()[1] == "  dependabot_secrets: Read-only (now No access)"


def test_a_metadata_read_the_map_does_not_name_is_no_gap() -> None:
    wanted = {"contents": "write"}

    assert gaps(wanted, {"contents": "write", "metadata": "read"}) == []
