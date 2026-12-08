"""The stamp passes its own hooks before the first commit (#71, #116)."""

from __future__ import annotations

from pathlib import Path

from pandoscope.org.forge import CommandNotFound
from pandoscope.org.plan import Repo
from pandoscope.org.reposync import StepReport, repo_steps

from .fakes import FakeRun
from .test_reposync import APP, NOT_FOUND, VIEW, FakeStamp, sync

PREK = ("prek", "run", "--all-files")
PREK_FAILED = """\
command failed (exit 1) in cwd=/w/app: prek run --all-files
stdout: check json...............................................Passed
disambiguate --lint......................................Failed
- hook id: disambiguate-lint
- exit code: 1

  docs/glossary: README.md is missing
disambiguate --drift.....................................Failed
- hook id: disambiguate-drift
- exit code: 1
stderr:"""


def test_the_stamp_s_hooks_run_over_every_file_before_the_commit(
    tmp_path: Path,
) -> None:
    fake, stamp = FakeRun(errors={VIEW: NOT_FOUND}), FakeStamp()
    sync(fake, stamp, tmp_path)

    commands = fake.commands()
    assert fake.calls[commands.index(PREK)][1] == tmp_path / "app"
    add = commands.index(("git", "add", "-A"))
    commit = next(i for i, cmd in enumerate(commands) if cmd[:2] == ("git", "commit"))
    assert add < commands.index(PREK) < commit


def test_a_stamp_that_fails_its_hooks_is_never_pushed_and_the_run_stops(
    tmp_path: Path,
) -> None:
    fake = FakeRun(errors={VIEW: NOT_FOUND, PREK: PREK_FAILED})
    reconciled: list[str] = []

    def reconcile(repo: Repo) -> StepReport:
        reconciled.append(repo.name)
        return StepReport("reconcile", "converged")

    reports = repo_steps(
        "o",
        APP,
        tmp_path,
        run=fake,
        stamp=FakeStamp(),
        template_ref="v5.0.2",
        reconcile=reconcile,
    )

    assert [(report.step, report.state) for report in reports] == [
        ("exists", "created"),
        ("first commit", "FAILED"),
    ]
    text = "\n".join(reports[1].lines)
    assert "disambiguate --lint" in text
    assert "disambiguate-drift" in text
    assert "Passed" not in text
    commands = fake.commands()
    assert not any(cmd[:2] == ("git", "commit") or "push" in cmd for cmd in commands)
    assert reconciled == []


def test_a_stamp_without_hook_configuration_is_committed_without_prek(
    tmp_path: Path,
) -> None:
    """A stamp without a configuration has no hooks; prek would refuse it."""
    refused = "command failed (exit 2) in cwd=/w/app: prek run --all-files"
    fake = FakeRun(errors={VIEW: NOT_FOUND, PREK: refused})
    reports = sync(fake, FakeStamp(hooks=False), tmp_path)

    assert reports["first commit"].state == "stamped"
    commands = fake.commands()
    assert PREK not in commands
    assert any("push" in cmd for cmd in commands)


def test_without_prek_the_stamp_is_never_pushed(tmp_path: Path) -> None:
    """Without prek the template installs no hooks: git commit would check nothing."""
    missing = CommandNotFound("command not found: prek")
    fake = FakeRun(errors={VIEW: NOT_FOUND, PREK: missing})
    reports = sync(fake, FakeStamp(), tmp_path)

    assert reports["first commit"].state == "FAILED"
    assert "prek" in " ".join(reports["first commit"].lines)
    assert not any("push" in cmd for cmd in fake.commands())
