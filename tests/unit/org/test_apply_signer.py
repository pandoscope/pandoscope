"""
``apply repo``: its commits are the org's agent's, against the fakes (#77).

The ruling on finding 3 of the trial of #86: the agent authors and signs the
stamp commit, or apply refuses before any write; it never falls back to
another identity. The snapshot commit, which apply prints for the owner to
run, is the agent's the same way (the principal, 2026-12-04).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from .forgefake import FakeForge, LiveRepo
from .metafixture import AGENT_IDENTITY, make_meta
from .test_apply import Run

AGENT_EMAIL = AGENT_IDENTITY.split("<")[1].rstrip(">")


def test_the_stamp_commit_is_authored_and_signed_by_the_org_s_agent(
    tmp_path: Path,
) -> None:
    """Finding 3 of the trial of #86: it took the runner's global git identity."""
    meta, forge = make_meta(tmp_path), FakeForge()

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 0, run.states()
    (commit,) = forge.commits
    assert f"--author={AGENT_IDENTITY}" in commit
    assert "-S" in commit
    assert "user.name=helper-bot" in commit
    assert f"user.email={AGENT_IDENTITY.split('<')[1].rstrip('>')}" in commit
    assert f"include.path={meta / '.secrets' / 'agent.gitconfig'}" in commit
    message = commit[commit.index("-m") + 1]
    assert "Reproducible: a second stamp of these inputs is expected to match" in (
        message
    )


def other_signer(meta: Path) -> None:
    """Name a signing program in the agent's config that the fake forge lacks."""
    config = meta / ".secrets" / "agent.gitconfig"
    config.write_text(
        f'{config.read_text()}[gpg "ssh"]\n\tprogram = /opt/other-signer\n'
    )


@pytest.mark.parametrize("terminal", [True, False])
@pytest.mark.parametrize(
    ("setup", "said"),
    [
        (
            lambda meta, forge: (meta / ".secrets" / "agent.gitconfig").unlink(),
            "agent.gitconfig is missing",
        ),
        (
            lambda meta, forge: forge.signing_keys.update({"helper-bot": []}),
            "is not one of helper-bot's SSH signing keys on the forge",
        ),
        (
            # Finding 4 of the mythos review of #86: the forge holds the key,
            # and its private half is not loaded in ssh-agent.
            lambda meta, forge: setattr(forge, "loadable", False),
            "its private half must be loadable (ssh-agent)",
        ),
        (
            # Finding 2 of the second mythos review of #86: git signs with
            # gpg.ssh.program, which here does not hold the agent's key.
            lambda meta, forge: other_signer(meta),
            "/opt/other-signer said",
        ),
    ],
    ids=[
        "no config",
        "key not on the forge",
        "private half not loadable",
        "another signing program",
    ],
)
def test_a_stamp_the_agent_cannot_sign_is_refused_after_the_plan_before_any_write(
    tmp_path: Path,
    setup: Callable[[Path, FakeForge], object],
    said: str,
    *,
    terminal: bool,
) -> None:
    """
    The ruling on finding 3 of the trial of #86: never another identity.

    Finding 4 of the fourth sonnet review of #86: refused as a missing workflow
    scope is, after the plan with exit 1, not with exit 2 and no plan.
    """
    meta, forge = make_meta(tmp_path), FakeForge()
    setup(meta, forge)
    asked: list[bool] = []

    def confirm() -> bool:
        asked.append(True)
        return True

    run = Run(meta, forge, tmp_path / "w", confirm=confirm if terminal else None)

    assert run.code == 1
    # The reason first, then the plan it refuses.
    assert run.heads()[-2:] == ["refused", "plan"]
    assert ("o/lean first commit", "CHANGE") in run.states()
    [refused] = run.shown[-2][1]
    assert refused.state == "INFO"
    assert refused.text.startswith("refused before any write: ")
    assert said in refused.text
    assert asked == []
    assert forge.writes() == []
    assert forge.commits == []
    assert not (meta / "snapshot").exists()


def test_a_relative_meta_signs_the_stamp_with_the_agent_s_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Finding 4 of the mythos review of #86: a relative include.path.

    Git reads it from the stamp's directory, where the agent's config is not.
    """
    make_meta(tmp_path)
    monkeypatch.chdir(tmp_path)
    meta, forge = Path("meta"), FakeForge()

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 0, run.states()
    (commit,) = forge.commits
    config = tmp_path / "meta" / ".secrets" / "agent.gitconfig"
    assert f"include.path={config}" in commit


def as_agent(meta: Path) -> str:
    """The git options that make a commit in ``meta`` the agent's, as apply prints."""
    config = meta / ".secrets" / "agent.gitconfig"
    return (
        f"git -C {meta} -c include.path={config}"
        f" -c user.name=helper-bot -c user.email={AGENT_EMAIL} commit -S -F "
    )


def test_the_snapshot_commit_apply_prints_is_the_agent_s(tmp_path: Path) -> None:
    """Every commit of the flow is the agent's, signed; none takes the runner's."""
    meta, forge = make_meta(tmp_path), FakeForge()

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 0, run.states()
    ready = run.records()[-1]
    assert ready.state == "INFO"
    assert as_agent(meta) in ready.text


def test_a_refusal_s_snapshot_commit_is_the_agent_s_too(tmp_path: Path) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.repos["lean"] = LiveRepo("lean", True, "A trial project.", ["main"])
    forge.hold_stamp("lean")

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 1
    ready = run.records()[-1]
    assert ready.state == "INFO"
    assert as_agent(meta) in ready.text


def test_a_snapshot_the_agent_cannot_sign_names_the_setup_and_someone_has_to_act(
    tmp_path: Path,
) -> None:
    """
    Git skips an include.path that is missing and would sign as the runner.

    The record names the setup first, is MANUAL, and still gives the commands.
    """
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.repos["lean"] = LiveRepo("lean", True, "A trial project.", ["main"])
    forge.hold_stamp("lean")
    (meta / ".secrets" / "agent.gitconfig").unlink()

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 1
    ready = run.records()[-1]
    assert ready.state == "MANUAL"
    assert "agent.gitconfig is missing" in ready.text
    assert as_agent(meta) in ready.text
    assert forge.writes() == []
