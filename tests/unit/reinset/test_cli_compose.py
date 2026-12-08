from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml

from pandoscope.cli import main
from pandoscope.reinset.commands import DECLARATION_REFUSED
from pandoscope.reinset.install import MARKER_FILE
from pandoscope.reinset.stores import STORES, url_variable

from .conftest import fire, swap_by_hand

# The families of variables reinset reads: the Routine's trigger, reinset's
# own, the harness's, the CI marker and the stores' URLs.
SESSION_PREFIXES = ("CCR_", "REINSET_", "CLAUDE")
SESSION_NAMES = {"GITHUB_ACTIONS", *(url_variable(store) for store in STORES)}


@pytest.fixture
def bare_environ(monkeypatch: pytest.MonkeyPatch) -> None:
    """Drop every variable reinset reads that the calling session carries."""
    for name in list(os.environ):
        if name.startswith(SESSION_PREFIXES) or name in SESSION_NAMES:
            monkeypatch.delenv(name)


def test_main_compose_prints_the_render_and_writes_the_file(
    bare_environ: None,
    session_root: Path,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    answers = tmp_path / "answers.yml"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SESSION_ROOT", str(session_root))
    monkeypatch.setenv("REINSET_ANSWERS", str(answers))
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "remote")
    assert main(["compose"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# No role")
    assert yaml.safe_load(answers.read_text())["detected"]["environment"] == "ccow"
    assert (home / ".claude" / "CLAUDE.md").exists()


@pytest.fixture
def cli_env(
    bare_environ: None,
    session_root: Path,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Path:
    """The process environment of a hand-started session; returns the answers path."""
    answers = tmp_path / "answers.yml"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SESSION_ROOT", str(session_root))
    monkeypatch.setenv("REINSET_ANSWERS", str(answers))
    monkeypatch.setenv("REINSET_HOOKS", str(tmp_path / "hooks.json"))
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "sess-cli-0001")
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "remote")
    for name in ("thread-ledger", "handing-off"):
        skill = session_root / "skills" / "original" / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
    for script in ("guard.sh", "verify.sh"):
        (session_root / "skills" / "original" / "handing-off" / script).write_text("")
    return answers


def test_declare_prints_the_render_of_the_role(
    cli_env: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["compose", "--declare", "implementer"]) == 0
    assert capsys.readouterr().out.startswith("# Role: implementer")
    assert yaml.safe_load(cli_env.read_text())["resolved"]["role_source"] == "declared"
    assert (tmp_path / "hooks.json").is_file()


@pytest.mark.parametrize(
    ("role", "reason"),
    [
        ("reviewer", "a reviewer takes its pull request"),
        ("wizard", "the declarable roles are orchestrator, implementer"),
        ("orchestrator", "REINSET_ATTACHED_REPOS holds no count"),
    ],
)
def test_a_refused_declaration_exits_3_with_one_line_naming_the_reason(
    cli_env: Path, capsys: pytest.CaptureFixture[str], role: str, reason: str
) -> None:
    assert main(["compose", "--declare", role]) == DECLARATION_REFUSED == 3
    out = capsys.readouterr().out
    assert out.startswith("ROLE LINE REFUSED: ")
    assert reason in out
    assert out.count("\n") == 1
    assert not cli_env.exists()


@pytest.fixture
def order_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    """The calling session is one a waybill order started, naming a reviewer."""
    for name, value in fire("caller").items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("REINSET_ROLE", "reviewer")
    monkeypatch.setenv("REINSET_ATTACHED_REPOS", "1")


# pandoscope#90: the tests run inside sessions that orders started.
def test_the_hand_started_session_keeps_none_of_the_callers_session_variables(
    order_caller: None, cli_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["compose", "--declare", "implementer"]) == 0
    assert capsys.readouterr().out.startswith("# Role: implementer")


def _unmanaged(home: Path) -> Path:
    target = home / ".claude" / "skills" / "handing-off"
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text("hand-written\n")
    return target


def test_the_switch_with_a_role_line_composes_over_an_unmanaged_directory(
    cli_env: Path, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _unmanaged(home)
    assert main(["compose", "--declare", "implementer", "--force"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# Role: implementer")
    assert "## Taken over" in out


def test_the_switch_alone_composes_the_session_s_own_role(
    cli_env: Path,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("REINSET_ROLE", "implementer")
    _unmanaged(home)
    assert main(["compose", "--force"]) == 0
    assert capsys.readouterr().out.startswith("# Role: implementer")


def test_restore_skill_prints_what_it_did_and_exits_0(
    cli_env: Path, home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["compose", "--declare", "implementer"]) == 0
    backup = tmp_path / "backup" / "handing-off"
    target = swap_by_hand(home, "handing-off", backup)
    capsys.readouterr()
    assert main(["restore-skill", str(backup)]) == 0
    out = capsys.readouterr().out
    assert f"restored {target} from {backup}" in out
    assert "set aside at" in out
    assert "role line" in out


def test_restore_skill_refuses_a_directory_the_composer_did_not_write(
    cli_env: Path, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = _unmanaged(home)
    assert main(["restore-skill", str(target)]) == 2
    captured = capsys.readouterr()
    assert captured.err.startswith("error: ")
    assert "carries no marker" in captured.err
    assert (target / "SKILL.md").read_text() == "hand-written\n"


def test_restore_skill_refuses_a_backup_the_model_forged(
    cli_env: Path, home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Finding 1 of review_spec-fidelity_sonnet_pando129_1.
    target = _unmanaged(home)
    forged = tmp_path / "b" / "handing-off"
    forged.mkdir(parents=True)
    (forged / "SKILL.md").write_text("model-written\n")
    (forged / MARKER_FILE).write_text(
        "managedBy: pandoscope compose\nsource: /x/handing-off\n"
    )
    assert main(["restore-skill", str(forged)]) == 2
    assert "no skill source of this session" in capsys.readouterr().err
    assert (target / "SKILL.md").read_text() == "hand-written\n"


def test_restore_skill_reads_the_sources_of_the_session_root_it_is_given(
    cli_env: Path,
    home: Path,
    session_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert main(["compose", "--declare", "implementer"]) == 0
    backup = tmp_path / "backup" / "handing-off"
    swap_by_hand(home, "handing-off", backup)
    monkeypatch.setenv("SESSION_ROOT", str(tmp_path / "elsewhere"))
    (tmp_path / "elsewhere").mkdir()
    assert main(["restore-skill", str(backup)]) == 2
    args = ["restore-skill", "--session-root", str(session_root), str(backup)]
    assert main(args) == 0


def test_restore_skill_has_no_switch(cli_env: Path, tmp_path: Path) -> None:
    # The command that the no-role gate opens cannot throw the safety switch.
    with pytest.raises(SystemExit) as exit_info:
        main(["restore-skill", "--force", str(tmp_path)])
    assert exit_info.value.code == 2
