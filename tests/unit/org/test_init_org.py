"""``init org``: the first org file of an org, in a new directory (#96)."""

from __future__ import annotations

import argparse
import os
import stat
from pathlib import Path

import pytest

from pandoscope.cli import build_parser
from pandoscope.org.orgsection import MERGE_BOT, RULESETS
from pandoscope.org.orgverbs import run_init_org
from pandoscope.org.planfile import read_agent, read_plan, read_section
from pandoscope.org.wizard import no_terminal

from .orgfake import OrgForge

FLAGS = [
    "--project",
    "lean",
    "--description",
    "A trial project.",
    "--approver",
    "human",
    "--agent",
    "helper-bot",
    "--forge-plan",
    "free",
    "--protection",
    "merge-bot",
    "--agent-signing-key",
    "~/.ssh/helper-bot-signing.pub",
]


def parsed(meta: Path, *flags: str) -> argparse.Namespace:
    return build_parser().parse_args(["init", "org", "o", "--meta", str(meta), *flags])


@pytest.mark.xfail(strict=True)
def test_init_org_writes_the_org_file_and_one_empty_file_per_secret(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = tmp_path / "meta", OrgForge()

    code = run_init_org(parsed(meta, *FLAGS), run=forge, confirm=lambda: True)

    out = capsys.readouterr().out
    assert code == 0
    assert out.splitlines()[0] == (
        "acting as principal (gh); commits carry helper-bot, the org file's agent"
    )
    org_file = meta / "org.yml"
    names = [repo.name for repo in read_plan(org_file, "o")]
    assert names == [
        "meta",
        "lean",
        "session-memory",
        "decision-memory",
        "evidence-memory",
        "waybill",
    ]
    assert read_agent(org_file) == "helper-bot"
    section = read_section(org_file)
    assert section is not None
    assert (section.plan, section.protection) == ("free", MERGE_BOT)
    assert section.release_bot.name == "o-release-bot"
    assert section.release_bot.slug is None
    secrets = meta / ".secrets"
    assert stat.S_IMODE(os.stat(secrets).st_mode) == 0o700
    assert sorted(path.name for path in secrets.iterdir()) == [
        "LABELS_TOKEN",
        "PUSH_BLOCKLIST",
        "agent.gitconfig",
    ]
    assert "PROJECT_BOARD_TOKEN" not in org_file.read_text() + out
    for name in ("LABELS_TOKEN", "PUSH_BLOCKLIST"):
        path = secrets / name
        assert path.read_bytes() == b""
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
        assert f"  {path}: " in out
    assert not (secrets / "RELEASE_BOT_PRIVATE_KEY.pem").exists()
    assert (meta / ".gitignore").read_text() == ".secrets/\n"
    assert forge.writes() == []


def test_without_a_terminal_init_org_names_every_missing_flag_and_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = tmp_path / "meta", OrgForge()

    code = run_init_org(parsed(meta, "--project", "lean"), run=forge)

    assert code == 2
    out = capsys.readouterr().out
    assert out.startswith("not written: without a terminal")
    for flag in ("--description", "--approver", "--agent", "--forge-plan"):
        assert flag in out
    assert "--project" not in out
    assert not meta.exists()
    assert forge.calls == []


def test_with_every_flag_and_no_terminal_init_org_shows_the_screen_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta = tmp_path / "meta"

    code = run_init_org(parsed(meta, *FLAGS), run=OrgForge())

    assert code == 1
    out = capsys.readouterr().out
    assert f"{meta / 'org.yml'} would hold:" in out
    assert "nothing is written on the forge" in out
    assert out.splitlines()[-1].startswith("not written:")
    assert not meta.exists()


def test_at_a_terminal_it_asks_the_plan_offering_the_forge_s_and_the_protection(
    tmp_path: Path,
) -> None:
    meta, forge = tmp_path / "meta", OrgForge()
    forge.plan = "team"
    asked: list[str] = []

    def ask(prompt: str) -> str:
        asked.append(prompt)
        return {"forge plan": "", "protection": ""}.get(
            next((key for key in ("forge plan", "protection") if key in prompt), ""),
            "x",
        )

    flags = FLAGS[:8]
    code = run_init_org(parsed(meta, *flags), run=forge, ask=ask, confirm=lambda: True)

    assert code == 0
    assert any("[team]" in prompt for prompt in asked)
    section = read_section(meta / "org.yml")
    assert section is not None
    assert (section.plan, section.protection) == ("team", RULESETS)


def test_a_refused_confirmation_writes_nothing(tmp_path: Path) -> None:
    meta = tmp_path / "meta"

    code = run_init_org(parsed(meta, *FLAGS), run=OrgForge(), confirm=lambda: False)

    assert code == 1
    assert not meta.exists()


def test_a_meta_that_is_not_a_new_directory_is_refused(tmp_path: Path) -> None:
    meta = tmp_path / "meta"
    meta.mkdir()
    (meta / "README.md").write_text("x\n")

    with pytest.raises(ValueError, match="is not a new directory"):
        run_init_org(parsed(meta, *FLAGS), run=OrgForge(), confirm=lambda: True)


def test_a_meta_holding_an_org_file_points_at_status_org(tmp_path: Path) -> None:
    meta = tmp_path / "meta"
    meta.mkdir()
    (meta / "org.yml").write_text("org: o\n")

    with pytest.raises(ValueError, match=r"pandoscope status org --meta"):
        run_init_org(parsed(meta, *FLAGS), run=OrgForge(), confirm=lambda: True)


def test_a_meta_through_a_symlink_of_the_user_names_the_resolved_path(
    tmp_path: Path,
) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)

    with pytest.raises(ValueError, match="pass the resolved path instead") as error:
        run_init_org(parsed(link / "meta", *FLAGS), run=OrgForge())

    assert f"--meta {os.path.realpath(link / 'meta')}" in str(error.value)
    assert "\n" not in str(error.value)


def test_an_account_that_does_not_own_the_org_is_refused_naming_as(
    tmp_path: Path,
) -> None:
    forge = OrgForge()
    del forge.members["principal"]

    with pytest.raises(ValueError, match="is not an owner of o") as error:
        run_init_org(parsed(tmp_path / "meta", *FLAGS), run=forge, confirm=lambda: True)

    assert "--as" in str(error.value)
    assert not (tmp_path / "meta").exists()


def test_an_org_holding_repositories_the_default_plan_lacks_is_refused(
    tmp_path: Path,
) -> None:
    forge = OrgForge()
    forge(["gh", "repo", "create", "o/other", "--private", "--description", "x"])

    with pytest.raises(ValueError, match=r"the default plan lacks: \['other'\]"):
        run_init_org(parsed(tmp_path / "meta", *FLAGS), run=forge, confirm=lambda: True)


def test_a_refused_forge_read_is_one_error_line(tmp_path: Path) -> None:
    forge = OrgForge()
    forge.offline = True

    with pytest.raises(RuntimeError) as error:
        run_init_org(parsed(tmp_path / "meta", *FLAGS), run=forge, confirm=lambda: True)

    assert "\n" not in str(error.value)
    assert "was refused" in str(error.value)


def test_no_terminal_refuses_a_question_instead_of_asking() -> None:
    with pytest.raises(ValueError, match="no terminal"):
        no_terminal("protection: ")


def test_the_merge_bot_line_says_what_holds_main_on_the_free_plan(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 6 of the real run of #96: no promise that people hold no write."""
    meta, forge = tmp_path / "meta", OrgForge()

    run_init_org(parsed(meta, *FLAGS), run=forge, confirm=lambda: True)

    line = next(
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("protection of main:")
    )
    assert "nothing on the forge holds main" in line
    assert "collaborator settings keep people at triage" in line
    assert "people hold no write" not in line
