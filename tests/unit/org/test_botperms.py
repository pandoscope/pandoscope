"""The release bot's permissions on GitHub against those org.yml names (#181)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from pandoscope.org.apppermissions import setting
from pandoscope.org.botperms import Gap, gap_block, gaps, held_by, installed, report
from pandoscope.org.forge import Run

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


def test_the_block_prints_a_name_it_has_no_label_for_as_it_stands() -> None:
    said = gap_block("o", "o-release-bot", [Gap("dependabot_secrets", "read", None)])

    assert said.splitlines()[1] == "  dependabot_secrets: Read-only (now No access)"


def test_a_metadata_read_the_map_does_not_name_is_no_gap() -> None:
    wanted = {"contents": "write"}

    assert gaps(wanted, {"contents": "write", "metadata": "read"}) == []


# The installation holds what an owner has accepted of what the app requests (#186).
RED = pytest.mark.xfail(strict=True, reason="red: #186")
INSTALLATIONS = "https://github.com/organizations/o/settings/installations"
WAITS = f"""\
the release bot o-release-bot holds permissions org.yml names that wait for \
an owner's acceptance on its installation in o:
  Issues: Read and write (Repository permissions; the installation now Read-only)
an owner of o accepts them on the entry of o-release-bot at {INSTALLATIONS};
apply org checks again on its next run."""
NO_INSTALLATION = (
    "the release bot o-release-bot has no installation in o, so it holds none of"
    " the permissions org.yml names there: an owner of o installs it, and finds it"
    f" at {INSTALLATIONS}; apply org checks again on its next run."
)


def answering(installations: str | Exception) -> Run:
    """A forge that holds ``WANTED`` on the app and answers ``installations``."""

    def run(cmd: Sequence[str], cwd: Path | None) -> str:
        path = next(arg for arg in cmd[2:] if not arg.startswith("--"))
        if path.startswith("apps/"):
            return json.dumps({"slug": "o-release-bot", "permissions": WANTED})
        assert path == "orgs/o/installations?per_page=100", cmd
        if isinstance(installations, Exception):
            raise installations
        return installations

    return run


@RED
def test_the_installation_s_permissions_are_read_from_the_org_s_installations() -> None:
    forge = OrgForge()
    forge.apps = ["other-app", "o-release-bot"]
    forge.app_permissions["o-release-bot"] = WANTED
    forge.installation_permissions["o-release-bot"] = {"issues": "read"}

    assert installed("o", "o-release-bot", forge) == {"issues": "read"}
    assert (
        "gh",
        "api",
        "--paginate",
        "--slurp",
        "orgs/o/installations?per_page=100",
    ) in forge.calls


@RED
def test_an_app_without_an_installation_in_the_org_has_none() -> None:
    forge = OrgForge()
    forge.apps = ["other-app"]

    assert installed("o", "o-release-bot", forge) is None


@RED
def test_an_installation_below_the_app_waits_for_acceptance() -> None:
    forge = OrgForge()
    forge.apps = ["o-release-bot"]
    forge.app_permissions["o-release-bot"] = WANTED
    forge.installation_permissions["o-release-bot"] = {**WANTED, "issues": "read"}

    assert report("o", "o-release-bot", WANTED, forge) == WAITS


def test_an_app_that_lacks_a_permission_keeps_the_app_s_block_alone() -> None:
    forge = OrgForge()
    forge.apps = ["o-release-bot"]
    forge.app_permissions["o-release-bot"] = {**WANTED, "issues": "read"}

    said = report("o", "o-release-bot", WANTED, forge)

    assert said == gap_block("o", "o-release-bot", [Gap("issues", "write", "read")])


@RED
def test_an_app_without_an_installation_is_said_in_one_line() -> None:
    forge = OrgForge()
    forge.app_permissions["o-release-bot"] = WANTED

    assert report("o", "o-release-bot", WANTED, forge) == NO_INSTALLATION


@RED
@pytest.mark.parametrize(
    "answer",
    [
        "",
        "not json\n",
        '{"installations": []}\n',
        '[{"installations": {}}]\n',
        '[{"installations": [{"app_slug": "o-release-bot"}]}]\n',
        RuntimeError("command failed (exit 1): gh api\nstderr: HTTP 403 Forbidden"),
    ],
    ids=["empty", "not-json", "no-pages", "no-list", "no-perms", "refused"],
)
def test_an_unreadable_installation_listing_is_said_unchecked_in_one_line(
    answer: str | Exception,
) -> None:
    said = report("o", "o-release-bot", WANTED, answering(answer))

    assert said is not None
    assert said.startswith(
        "could not check the installation of the release bot o-release-bot in o"
        " against org.yml: "
    )
    assert said.endswith("apply org checks again on its next run.")
    assert "\n" not in said
