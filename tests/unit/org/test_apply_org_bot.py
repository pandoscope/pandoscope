"""``apply org`` and the release bot's permissions, as ``org.yml`` names them (#181)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pandoscope.org import botperms
from pandoscope.org.blockyaml import block_yaml
from pandoscope.org.botflow import create_release_bot
from pandoscope.org.forge import run as local_git
from pandoscope.org.orgverbs import run_apply_org

from .metafixture import open_config_pull
from .orgfake import ORG_SECTION, OrgForge
from .test_apply import stamp_answers
from .test_apply_org import NOW, Bot, apply, checkout, parsed, ready
from .test_botflow import CONVERSION, CONVERT, Flow
from .test_status_org import fresh

WHOLE = {"contents": "write", "issues": "write", "metadata": "read"}


def applied(
    meta: Path, forge: OrgForge, capsys: pytest.CaptureFixture[str]
) -> tuple[int, list[str], str]:
    """Run apply org, approved; return its exit code, its stdout's lines and stderr."""
    capsys.readouterr()
    code = run_apply_org(
        parsed(meta, "--workdir", str(meta.parent / "work")),
        run=forge,
        git=local_git,
        stamp_with=stamp_answers,
        ask=lambda _: "yes",
        create_bot=Bot(forge),
        now=lambda: NOW,
    )
    seen = capsys.readouterr()
    return code, seen.out.splitlines(), seen.err


def test_the_bootstrap_creates_the_app_with_exactly_the_permissions_of_org_yml(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)
    ready(meta)
    org_file = meta / "org.yml"
    data = block_yaml().load(org_file.read_text())
    data["org_settings"]["release_bot"]["permissions"] = WHOLE
    with org_file.open("w") as out:
        block_yaml().dump(data, out)
    flow = Flow()
    flow.fetch.answers[CONVERT] = json.dumps(
        {**CONVERSION, "permissions": WHOLE}
    ).encode()

    def browser(
        org: str, name: str, secrets: Path, permissions: dict[str, str]
    ) -> dict[str, Any]:
        return create_release_bot(
            org,
            name,
            secrets,
            permissions=permissions,
            fetch=flow.fetch,
            browse=flow.browse,
            ask=flow.ask,
        )

    _, lines = apply(meta, forge, capsys, bot=browser)

    assert flow.manifest()["default_permissions"] == WHOLE
    assert any(line.startswith("DONE     o release bot") for line in lines), lines


def recorded_bot(tmp_path: Path, forge: OrgForge, section: str = ORG_SECTION) -> Path:
    """A config that records the release bot, on a pull request with red checks."""
    section = section.replace(
        "    name: o-release-bot\n",
        "    name: o-release-bot\n    slug: o-release-bot\n    client_id: Iv1.ab\n",
    )
    meta = checkout(tmp_path, forge, section)
    open_config_pull(meta, forge, checks={"lint": "failure", "tests": "success"})
    return meta


def test_an_app_that_lacks_issues_write_gets_the_block_and_the_same_exit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = recorded_bot(tmp_path, forge)
    forge.app_permissions["o-release-bot"] = WHOLE
    code, out, err = applied(meta, forge, capsys)
    forge.app_permissions["o-release-bot"] = {**WHOLE, "issues": "read"}

    gap_code, gap_out, gap_err = applied(meta, forge, capsys)

    assert (gap_code, gap_out) == (code, out)
    assert err == ""
    assert gap_err == (
        "the release bot o-release-bot lacks permissions org.yml names;"
        " no API sets them, so a person sets them:\n"
        "  Issues: Read and write (Repository permissions; now Read-only)\n"
        "set each at"
        " https://github.com/organizations/o/settings/apps/o-release-bot/permissions"
        " and save;\n"
        "then an owner of o accepts the new permissions on the app's installation at"
        " https://github.com/organizations/o/settings/installations;\n"
        "apply org checks again on its next run.\n"
    )
    assert forge.writes() == []


@pytest.mark.xfail(strict=True)
def test_an_app_the_forge_does_not_answer_for_is_said_unchecked_and_exits_alike(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = recorded_bot(tmp_path, forge)
    forge.app_permissions["o-release-bot"] = WHOLE
    code, out, _ = applied(meta, forge, capsys)
    del forge.app_permissions["o-release-bot"]

    unread_code, unread_out, err = applied(meta, forge, capsys)

    assert (unread_code, unread_out) == (code, out)
    assert err.startswith(
        "could not check the permissions of the release bot o-release-bot"
    )
    assert "gh api apps/o-release-bot stderr: Not Found (HTTP 404)" in err
    assert len(err.splitlines()) == 1, err


UNREADABLE = ["", "not json\n", '{"slug": "o-release-bot"}\n']


@pytest.mark.parametrize("answer", UNREADABLE, ids=["empty", "not-json", "no-perms"])
def test_an_answer_that_names_no_permissions_is_said_unchecked_and_exits_alike(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], answer: str
) -> None:
    forge = OrgForge()
    meta = recorded_bot(tmp_path, forge)
    forge.app_permissions["o-release-bot"] = WHOLE
    code, out, _ = applied(meta, forge, capsys)
    forge.app_answers["o-release-bot"] = answer

    unread_code, unread_out, err = applied(meta, forge, capsys)

    assert (unread_code, unread_out) == (code, out)
    assert len(err.splitlines()) == 1, err
    assert err.startswith(
        "could not check the permissions of the release bot o-release-bot"
        " against org.yml: "
    )
    assert err.endswith("apply org checks again on its next run.\n")


def test_the_bootstrap_accepts_the_metadata_read_github_adds_to_every_app(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)
    ready(meta)
    wanted = {"contents": "write", "issues": "write"}
    org_file = meta / "org.yml"
    data = block_yaml().load(org_file.read_text())
    data["org_settings"]["release_bot"]["permissions"] = wanted
    with org_file.open("w") as out:
        block_yaml().dump(data, out)
    flow = Flow()
    flow.fetch.answers[CONVERT] = json.dumps(
        {**CONVERSION, "permissions": {**wanted, "metadata": "read"}}
    ).encode()

    def browser(
        org: str, name: str, secrets: Path, permissions: dict[str, str]
    ) -> dict[str, Any]:
        return create_release_bot(
            org,
            name,
            secrets,
            permissions=permissions,
            fetch=flow.fetch,
            browse=flow.browse,
            ask=flow.ask,
        )

    _, lines = apply(meta, forge, capsys, bot=browser)

    assert flow.manifest()["default_permissions"] == wanted
    assert any(line.startswith("DONE     o release bot") for line in lines), lines


def test_an_existing_app_s_metadata_read_is_no_gap_and_no_word(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    no_metadata = ORG_SECTION.replace("      metadata: read\n", "")
    meta = recorded_bot(tmp_path, forge, no_metadata)
    forge.app_permissions["o-release-bot"] = WHOLE

    _, _, err = applied(meta, forge, capsys)

    assert err == ""


# The installation holds what an owner has accepted of what the app requests (#186).
INSTALLATIONS = "https://github.com/organizations/o/settings/installations"


def unchecked(
    meta: Path,
    forge: OrgForge,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[int, list[str]]:
    """Run apply org without the release bot's check; return its exit and stdout."""
    with monkeypatch.context() as patched:
        patched.setattr(botperms, "report", lambda *_: None)
        code, out, err = applied(meta, forge, capsys)
    assert err == ""
    return code, out


def test_an_installation_that_has_not_accepted_issues_write_waits_and_exits_alike(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = recorded_bot(tmp_path, forge)
    forge.app_permissions["o-release-bot"] = WHOLE
    code, out, err = applied(meta, forge, capsys)
    forge.installation_permissions["o-release-bot"] = {**WHOLE, "issues": "read"}

    wait_code, wait_out, wait_err = applied(meta, forge, capsys)

    assert (wait_code, wait_out) == (code, out)
    assert err == ""
    assert wait_err == (
        "the release bot o-release-bot holds permissions org.yml names that wait"
        " for an owner's acceptance on its installation in o:\n"
        "  Issues: Read and write"
        " (Repository permissions; the installation now Read-only)\n"
        "an owner of o accepts them on the entry of o-release-bot"
        f" at {INSTALLATIONS};\n"
        "apply org checks again on its next run.\n"
    )
    assert forge.writes() == []


def test_no_installation_of_the_release_bot_is_one_line_and_changes_nothing_else(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    forge = OrgForge()
    meta = recorded_bot(tmp_path, forge)
    forge.app_permissions["o-release-bot"] = WHOLE
    forge.apps = []
    code, out = unchecked(meta, forge, capsys, monkeypatch)

    none_code, none_out, err = applied(meta, forge, capsys)

    assert (none_code, none_out) == (code, out)
    assert err == (
        "the release bot o-release-bot has no installation in o, so it holds none of"
        " the permissions org.yml names there: an owner of o installs it, and finds"
        f" it at {INSTALLATIONS}; apply org checks again on its next run.\n"
    )


def test_a_refused_installation_listing_is_one_line_and_changes_nothing_else(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    forge = OrgForge()
    meta = recorded_bot(tmp_path, forge)
    forge.app_permissions["o-release-bot"] = WHOLE
    forge.refused_org.add("installations")
    code, out = unchecked(meta, forge, capsys, monkeypatch)

    refused_code, refused_out, err = applied(meta, forge, capsys)

    assert (refused_code, refused_out) == (code, out)
    assert len(err.splitlines()) == 1, err
    assert err.startswith(
        "could not check the installation of the release bot o-release-bot in o"
        " against org.yml: "
    )
    assert err.endswith("apply org checks again on its next run.\n")
