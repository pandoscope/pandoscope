"""The agent authors and signs a stamp commit (the ruling on finding 3, #86's trial)."""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

import pytest

from pandoscope.org.forge import run as local_git
from pandoscope.org.signer import Signer, SignerSetup, agent_signer, require_signed

from .forgefake import FakeForge
from .metafixture import AGENT_IDENTITY, AGENT_KEY, make_meta


def signer(meta: Path, env: dict[str, str] | None = None) -> Signer:
    return agent_signer(
        meta, "helper-bot", run=FakeForge(), git=local_git, env=env or {}
    )


def config(meta: Path, text: str) -> None:
    (meta / ".secrets" / "agent.gitconfig").write_text(text)


def test_the_signer_is_the_agent_with_its_noreply_address(tmp_path: Path) -> None:
    found = signer(make_meta(tmp_path))
    assert found.identity == AGENT_IDENTITY


def test_a_key_given_as_itself_is_compared_with_the_forge_s(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    config(meta, f"[gpg]\n\tformat = ssh\n[user]\n\tsigningkey = key::{AGENT_KEY}\n")
    assert signer(meta).login == "helper-bot"


def test_a_private_key_path_reads_the_public_key_beside_it(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    private = meta / ".secrets" / "agent_signing"
    config(meta, f"[gpg]\n\tformat = ssh\n[user]\n\tsigningkey = {private}\n")
    assert signer(meta).login == "helper-bot"


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("[user]\n\tsigningkey = ABCD1234\n", "gpg.format=''"),
        ("[gpg]\n\tformat = openpgp\n[user]\n\tsigningkey = AB\n", "with an SSH key"),
        ("[gpg]\n\tformat = ssh\n", "user.signingkey=''"),
        ("[gpg]\n\tformat = ssh\n[user]\n\tsigningkey = k.pub\n", "relative path"),
        ("[gpg]\n\tformat = ssh\n[user]\n\tsigningkey = /no/key.pub\n", "not exist"),
    ],
)
def test_a_config_that_cannot_sign_as_the_agent_is_refused_naming_it(
    tmp_path: Path, text: str, said: str
) -> None:
    meta = make_meta(tmp_path)
    config(meta, text)
    with pytest.raises(SignerSetup, match=said):
        signer(meta)


# A gpg.ssh.program that git signs the stamp commit with instead of ssh-keygen.
OTHER_SIGNER = "/opt/other-signer"


@pytest.mark.parametrize("where", ["agent's config", "global config"])
@pytest.mark.parametrize("holds", [True, False], ids=["holds the key", "lacks it"])
def test_the_trial_signs_with_the_program_git_signs_the_stamp_with(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, where: str, *, holds: bool
) -> None:
    """
    Finding 2 of the second mythos review of #86: the trial ran ssh-keygen.

    Git signs the stamp commit with ``gpg.ssh.program`` as it reads it
    with the agent's config included, so the trial runs that program.
    """
    meta = make_meta(tmp_path)
    named = meta / ".secrets" / "agent.gitconfig"
    if where == "global config":
        # A global config of this test's own: the tests' one is shared.
        named = tmp_path / "global.gitconfig"
        shared = Path(os.environ["GIT_CONFIG_GLOBAL"])
        named.write_text(shared.read_text())
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(named))
    named.write_text(f'{named.read_text()}[gpg "ssh"]\n\tprogram = {OTHER_SIGNER}\n')
    forge = FakeForge()
    if holds:
        forge.signers.add(OTHER_SIGNER)

    def trial() -> Signer:
        return agent_signer(meta, "helper-bot", run=forge, git=local_git, env={})

    if holds:
        assert trial().login == "helper-bot"
    else:
        with pytest.raises(SignerSetup, match=f"cannot sign.*{OTHER_SIGNER} said"):
            trial()
    signed = [cmd[0] for cmd in forge.calls if cmd[1:3] == ("-Y", "sign")]
    assert signed == [OTHER_SIGNER]


def test_an_identity_from_the_environment_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SignerSetup, match="GIT_COMMITTER_EMAIL"):
        signer(make_meta(tmp_path), {"GIT_COMMITTER_EMAIL": "me@example.com"})


class Made:
    """Answer ``git log`` and ``git cat-file`` for one commit made elsewhere."""

    def __init__(self, names: str, body: str) -> None:
        self.names, self.body = names, body

    def __call__(self, cmd: Sequence[str], cwd: Path | None = None) -> str:
        return self.names if cmd[1] == "log" else self.body


@pytest.mark.parametrize(
    ("names", "body"),
    [
        (f"{AGENT_IDENTITY}\n{AGENT_IDENTITY}\n", "tree t\n"),
        (f"{AGENT_IDENTITY}\nrunner <r@example.com>\n", "tree t\ngpgsig x\n"),
    ],
)
def test_a_commit_not_signed_or_made_by_the_agent_is_not_pushed(
    tmp_path: Path, names: str, body: str
) -> None:
    found = signer(make_meta(tmp_path))
    with pytest.raises(ValueError, match="not pushed"):
        require_signed(tmp_path, found, Made(names, body))


def test_a_commit_the_agent_made_and_signed_passes(tmp_path: Path) -> None:
    found = signer(make_meta(tmp_path))
    names = f"{AGENT_IDENTITY}\n{AGENT_IDENTITY}\n"
    require_signed(tmp_path, found, Made(names, "tree t\ngpgsig x\n"))
