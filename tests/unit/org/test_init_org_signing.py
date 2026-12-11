"""
``init org`` lays out the agent's signing setup (#96).

The first ``apply org`` of the second real run was refused before the approval:
``.secrets/agent.gitconfig`` was missing, and nothing had said to write it.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from pandoscope.org.forge import run as local_git
from pandoscope.org.initorg import (
    OrgGiven,
    agent_gitconfig,
    draft_org,
    screen,
    unanswered,
    write_org,
)
from pandoscope.org.orgverbs import run_init_org
from pandoscope.org.signer import signing_config
from pandoscope.org.wizard import no_terminal

from .orgfake import OrgForge
from .test_init_org import FLAGS, parsed

KEY = "~/.ssh/helper-bot-signing.pub"


def without_key() -> list[str]:
    """Every flag of a complete run but ``--agent-signing-key``."""
    at = FLAGS.index("--agent-signing-key")
    return [*FLAGS[:at], *FLAGS[at + 2 :]]


def test_init_org_writes_the_agent_s_git_config_private_and_apply_reads_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta = tmp_path / "meta"

    code = run_init_org(parsed(meta, *FLAGS), run=OrgForge(), confirm=lambda: True)

    out = capsys.readouterr().out
    assert code == 0
    config = meta / ".secrets" / "agent.gitconfig"
    assert stat.S_IMODE(os.stat(config).st_mode) == 0o600
    assert signing_config(meta, "helper-bot", git=local_git) == (config, KEY)
    screen = next(line for line in out.splitlines() if "would name" in line)
    assert screen.startswith(f"{config} would name helper-bot's signing key {KEY}")
    assert f"wrote {config}: helper-bot signs with {KEY}" in out


def test_without_a_terminal_and_the_flag_init_org_names_it_and_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta = tmp_path / "meta"

    code = run_init_org(parsed(meta, *without_key()), run=OrgForge())

    assert code == 2
    out = capsys.readouterr().out
    assert out.startswith("not written: without a terminal")
    assert "--agent-signing-key" in out
    assert not meta.exists()


def test_at_a_terminal_it_asks_the_key_and_makes_a_relative_path_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meta = tmp_path / "meta"
    monkeypatch.chdir(tmp_path)
    asked: list[str] = []

    def ask(prompt: str) -> str:
        asked.append(prompt)
        return "keys/bot.pub"

    code = run_init_org(
        parsed(meta, *without_key()), run=OrgForge(), ask=ask, confirm=lambda: True
    )

    assert code == 0
    assert asked == ["path of helper-bot's public SSH signing key (its .pub): "]
    _, key = signing_config(meta, "helper-bot", git=local_git)
    assert key == str(tmp_path / "keys" / "bot.pub")


def test_a_key_path_with_a_quote_or_a_backslash_reads_back_unchanged(
    tmp_path: Path,
) -> None:
    key = '/keys/a "b" \\c.pub'
    (tmp_path / ".secrets").mkdir()
    (tmp_path / ".secrets" / "agent.gitconfig").write_text(agent_gitconfig(key))

    assert signing_config(tmp_path, "helper-bot", git=local_git)[1] == key


def test_an_agent_git_config_that_exists_is_neither_asked_for_nor_written_over(
    tmp_path: Path,
) -> None:
    meta = tmp_path / "meta"
    secrets = meta / ".secrets"
    secrets.mkdir(parents=True, mode=0o700)
    kept = "[gpg]\n\tformat = ssh\n[user]\n\tsigningkey = ~/.ssh/kept.pub\n"
    (secrets / "agent.gitconfig").write_text(kept)
    given = OrgGiven(
        project="lean",
        description="x",
        approvers=["human"],
        agent="helper-bot",
        forge_plan="free",
        protection="merge-bot",
    )

    lacking = unanswered(given, meta)
    draft = draft_org(
        "o", given, run=OrgForge(), ask=no_terminal, plan_read="free", meta=meta
    )
    write_org(meta, draft)

    assert lacking == []
    assert draft.signing_key is None
    assert (secrets / "agent.gitconfig").read_text() == kept
    assert "names the agent's signing key already" in "\n".join(screen(meta, draft))
