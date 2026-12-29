"""The verbs on the command line: status repo, apply repo, --json, exit codes (#77)."""

from __future__ import annotations

import io
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from pandoscope import cli
from pandoscope.cli import build_parser, main
from pandoscope.org.forge import run as local_git
from pandoscope.org.plan import Repo
from pandoscope.org.verbs import run_apply_repo, run_status_repo, terminal_confirm

from .fakes import TAG_COMMIT
from .forgefake import FakeForge, ForgeExec
from .metafixture import ORG_YML, commit_all, make_meta, open_config_pull
from .test_apply import NOW, Run, stamp_answers
from .test_repo_entry import ENTRY


def status(meta: Path, fake: FakeForge, *flags: str) -> int:
    args = build_parser().parse_args(
        ["status", "repo", "lean", "--meta", str(meta), *flags]
    )
    return run_status_repo(
        args, run=fake, git=local_git, exec_=ForgeExec(fake), now=lambda: NOW
    )


def test_status_prints_its_grade_first_then_a_line_per_record(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta = make_meta(tmp_path)

    code = status(meta, FakeForge())

    lines = capsys.readouterr().out.splitlines()
    assert code == 1
    assert lines[0].startswith("o/lean: member of o; config ")
    assert lines[0].endswith("grade: verified")
    assert lines[1].startswith("CHANGE   o/lean: absent in the snapshot;")


def test_json_prints_one_record_per_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta = make_meta(tmp_path)

    status(meta, FakeForge(), "--json")

    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert records[0]["text"].endswith("grade: verified")
    assert records[0]["grade"] == "verified"
    keys = {"what", "state", "text", "desired", "observed", "grade", "who"}
    assert all(set(record) == keys for record in records)
    assert records[1]["who"] == "owner"
    exists = next(r for r in records if r["what"] == "o/lean exists")
    assert (exists["desired"], exists["observed"]) == (
        "present",
        "not visible to principal",
    )


def test_a_status_that_cannot_read_live_exits_3(tmp_path: Path) -> None:
    meta, fake = make_meta(tmp_path), FakeForge()
    assert Run(meta, fake, tmp_path / "w").code == 0
    commit_all(meta, "chore(snapshot): o/lean after apply")
    fake.offline = True
    assert status(meta, fake) == 3


def test_apply_without_a_terminal_stops_after_the_plan(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, fake = make_meta(tmp_path), FakeForge()
    open_config_pull(meta, fake)
    args = build_parser().parse_args(["apply", "repo", "lean", "--meta", str(meta)])

    code = run_apply_repo(
        args,
        run=fake,
        git=local_git,
        exec_=ForgeExec(fake),
        stamp_with=stamp_answers,
        now=lambda: NOW,
    )

    out = capsys.readouterr().out
    assert code == 1
    assert "APPROVAL o/lean: approval needed" in out
    assert fake.writes() == []


@pytest.mark.parametrize(
    "flag",
    [
        ["--secrets", "s"],
        ["--release-bot-app", "a"],
        ["--release-bot-client-id", "c"],
        ["--board-url", "u"],
    ],
)
def test_the_generated_confs_flags_are_refused_with_exit_2(
    tmp_path: Path, flag: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    meta = make_meta(tmp_path)
    assert main(["status", "repo", "lean", "--meta", str(meta), *flag]) == 2
    assert flag[0] in capsys.readouterr().err


def test_a_standalone_repository_exits_2_naming_its_ticket(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "pandoscope.yml"
    path.write_text(ENTRY)
    assert main(["apply", "repo", str(path)]) == 2
    assert "pandoscope/pandoscope#79" in capsys.readouterr().err


def test_repo_sync_is_no_command() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["repo", "sync", "pandoscope.yml"])


def test_the_default_template_ref_is_the_release_with_the_readme_seed() -> None:
    """v5.1.0 carries agentic-engineering-template#342 (#77)."""
    assert Repo("lean", "A trial project.", {"a": "b"}).stamp_ref == "v5.1.0"


@pytest.mark.parametrize("verb", ["status", "apply"])
def test_status_and_apply_take_no_template_ref_but_the_entry_s(verb: str) -> None:
    """Point 5 of #97: no run stamps another commit than the entry names."""
    with pytest.raises(SystemExit):
        build_parser().parse_args([verb, "repo", "lean", "--template-ref", "main"])


PINNED_YML = ORG_YML.replace(
    "purpose: A trial project.\n",
    "purpose: A trial project.\n    template_ref: v5.0.2\n",
)


def test_status_plans_the_stamp_at_the_entry_s_template_ref(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta = make_meta(tmp_path, org_yml=PINNED_YML)

    status(meta, FakeForge())

    assert f"at v5.0.2, commit {TAG_COMMIT}" in capsys.readouterr().out


def test_apply_stamps_at_the_entry_s_template_ref(tmp_path: Path) -> None:
    meta, fake = make_meta(tmp_path, org_yml=PINNED_YML), FakeForge()
    open_config_pull(meta, fake)
    stamped: list[object] = []

    def recorded(
        directory: str, data: dict[str, str] | None = None, **given: object
    ) -> None:
        stamped.append(given.get("vcs_ref"))
        stamp_answers(directory, data)

    args = build_parser().parse_args(["apply", "repo", "lean", "--meta", str(meta)])
    code = run_apply_repo(
        args,
        run=fake,
        git=local_git,
        exec_=ForgeExec(fake),
        stamp_with=recorded,
        now=lambda: NOW,
        confirm=lambda: True,
    )

    assert code == 0
    assert stamped == [TAG_COMMIT]


def apply_cli(meta: Path, fake: FakeForge, *, approve: bool) -> int:
    open_config_pull(meta, fake)
    args = build_parser().parse_args(["apply", "repo", "lean", "--meta", str(meta)])
    return run_apply_repo(
        args,
        run=fake,
        git=local_git,
        exec_=ForgeExec(fake),
        stamp_with=stamp_answers,
        now=lambda: NOW,
        confirm=(lambda: True) if approve else None,
    )


def test_each_phase_of_apply_starts_with_a_heading_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Plan and result never run together in the text output (#86 review, 7)."""
    meta, fake = make_meta(tmp_path), FakeForge()

    assert apply_cli(meta, fake, approve=True) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == "plan:"
    result = lines.index("result:")
    assert lines[result - 1].startswith(("o/lean check: ", "NOTE     o/lean check: "))
    assert lines[result + 1].startswith("DONE     o/lean exists")


def test_a_refusal_says_so_before_its_drift_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, fake = make_meta(tmp_path), FakeForge()
    assert Run(meta, fake, tmp_path / "w").code == 0
    commit_all(meta, "chore(snapshot): o/lean after apply")
    fake.repos["lean"].variables["LABELS_SYNC_ENABLED"] = "false"

    assert apply_cli(meta, fake, approve=True) == 1

    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == "refused:"
    assert lines[2].startswith("o/lean: refused before any write: live differs")
    assert lines[3].startswith("DRIFT    o/lean variables LABELS_SYNC_ENABLED")


def test_force_is_a_flag_of_apply_alone() -> None:
    args = build_parser().parse_args(["apply", "repo", "lean", "--force"])
    assert args.force
    with pytest.raises(SystemExit):
        build_parser().parse_args(["status", "repo", "lean", "--force"])


def test_without_an_org_file_status_names_the_open_config_pull_request(
    tmp_path: Path,
) -> None:
    """Finding 9 of the trial of #86: the refusal on the default branch."""
    meta, fake = make_meta(tmp_path, org_yml=None), FakeForge()
    fake.pulls.append(
        {
            "number": 3,
            "html_url": "https://github.com/o/meta/pull/3",
            "head": {"ref": "claude/9-first-org-file", "sha": "d" * 40},
            "files": [{"filename": "org.yml", "status": "added"}],
        }
    )
    fake.pulls.append(
        {
            "number": 2,
            "html_url": "https://github.com/o/meta/pull/2",
            "head": {"ref": "docs", "sha": "e" * 40},
            "files": [{"filename": "README.md", "status": "modified"}],
        }
    )

    with pytest.raises(ValueError, match="before the first config pull request") as e:
        status(meta, fake)

    said = str(e.value)
    assert f"{meta} has no org.yml on main" in said
    assert (
        "run from branch claude/9-first-org-file of pull request"
        " https://github.com/o/meta/pull/3, which adds it"
    ) in said
    assert fake.writes() == []


def test_without_an_org_file_or_a_pull_request_adding_one_init_is_named(
    tmp_path: Path,
) -> None:
    meta, fake = make_meta(tmp_path, org_yml=None), FakeForge()

    with pytest.raises(ValueError, match="no open pull request of o/meta adds it") as e:
        status(meta, fake)

    assert f"pandoscope init repo --meta {meta}" in str(e.value)


BAD_GATEWAY = "command failed (exit 1): gh api\nstderr: Bad Gateway (HTTP 502)"


def test_a_status_whose_read_fails_after_the_caller_lookup_exits_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Point 3 of #97: ruling 6 of #75 gives a run that could not check exit 3."""
    meta, fake = make_meta(tmp_path), FakeForge()

    def flaky(cmd: Sequence[str], cwd: Path | None = None) -> str:
        if cmd[0] == "gh" and tuple(cmd[:3]) != ("gh", "api", "user"):
            raise RuntimeError(BAD_GATEWAY)
        return fake(cmd, cwd)

    args = build_parser().parse_args(["status", "repo", "lean", "--meta", str(meta)])
    code = run_status_repo(
        args, run=flaky, git=local_git, exec_=ForgeExec(fake), now=lambda: NOW
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 3
    assert lines[0].endswith("grade: unknown")
    assert "o/lean: live not read: Bad Gateway (HTTP 502)" in lines


@pytest.mark.parametrize(
    ("argv", "target"),
    [
        (["init", "repo", "--meta", "m"], "run_init_repo"),
        (["status", "repo", "lean"], "run_status_repo"),
        (["apply", "repo", "lean"], "run_apply_repo"),
    ],
)
def test_a_failed_forge_call_is_an_error_line_and_exit_3_not_a_traceback(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    target: str,
) -> None:
    """Point 3 of #97: only a ValueError became an error line."""

    def fails(*_: object, **__: object) -> int:
        raise RuntimeError(BAD_GATEWAY)

    monkeypatch.setattr(cli, target, fails)

    assert main(argv) == 3

    err = capsys.readouterr().err
    assert err.startswith("error: command failed (exit 1): gh api")
    assert "Bad Gateway (HTTP 502)" in err
    assert "Traceback" not in err


def test_a_read_that_fails_after_apply_wrote_is_a_failed_snapshot_and_exit_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The writes ran; the snapshot of what they did could not be taken."""
    meta, fake = make_meta(tmp_path), FakeForge()
    open_config_pull(meta, fake)

    def flaky(cmd: Sequence[str], cwd: Path | None = None) -> str:
        wrote = any(call[:3] == ("gh", "repo", "create") for call in fake.calls)
        if wrote and tuple(cmd) == ("gh", "api", "repos/o/lean"):
            raise RuntimeError(BAD_GATEWAY)
        return fake(cmd, cwd)

    args = build_parser().parse_args(["apply", "repo", "lean", "--meta", str(meta)])
    code = run_apply_repo(
        args,
        run=flaky,
        git=local_git,
        exec_=ForgeExec(fake),
        stamp_with=stamp_answers,
        now=lambda: NOW,
        confirm=lambda: True,
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 1
    assert "DONE     o/lean exists: created on the forge" in lines
    assert lines[-1].startswith("FAILED   o/lean snapshot: not taken")
    assert "Bad Gateway (HTTP 502)" in lines[-1]
    assert not (meta / "snapshot" / "lean.yml").exists()


class Terminal(io.StringIO):
    """A standard input that is a TTY, holding what the owner types."""

    def isatty(self) -> bool:
        return True


def test_the_approval_prompt_goes_to_stderr_so_stdout_holds_only_the_records(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Point 4 of #97: with --json at a terminal, stdout is one JSON object a line."""
    monkeypatch.setattr(sys, "stdin", Terminal("yes\n"))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)

    confirm = terminal_confirm("Approve? ")
    assert confirm is not None
    assert confirm()

    out, err = capsys.readouterr()
    assert out == ""
    assert err == "Approve? "


def test_a_run_piped_through_tee_still_asks_at_the_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 1 of the real run of #96: stdin alone makes the terminal."""
    monkeypatch.setattr(sys, "stdin", Terminal("yes\n"))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)

    confirm = terminal_confirm("Approve? ")

    assert confirm is not None
    assert confirm()
    assert capsys.readouterr().err == "Approve? "


def test_without_a_tty_on_stdin_there_is_no_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("yes\n"))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)

    assert terminal_confirm("Approve? ") is None
