"""The per-repo steps (#71): exists, first commit, reconcile and check."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from pandoscope.org.forge import CommandNotFound
from pandoscope.org.plan import Repo
from pandoscope.org.reconcile import Outcome
from pandoscope.org.reposync import StepReport, check_step, reconcile_report, repo_steps
from pandoscope.org.seed import ANSWERS_FILE, resolve_template_ref
from pandoscope.stamp import TEMPLATE_URL, copier_version

from .fakes import MAIN_COMMIT, TAG_COMMIT, FakeRun

APP = Repo(
    "app",
    "The app.",
    {"agentic_subtemplate": "template", "agentic_project_name": "App"},
)
PLAIN = Repo("notes", "Plain notes.", {})
NOT_FOUND = (
    "command failed (exit 1): gh api repos/o/app\nstderr: gh: Not Found (HTTP 404)"
)
VIEW = ("gh", "api", "repos/o/app")
BRANCHES = ("gh", "api", "repos/o/app/branches")
USER = ("gh", "api", "user")
CREATE = ("gh", "repo", "create")
HELPER = ("-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential")


DESCRIBE = {TAG_COMMIT: "v5.0.2", MAIN_COMMIT: "v5.0.2-3-g1b77b88"}


class FakeStamp:
    def __init__(self, describe: str | None = None) -> None:
        self.calls: list[tuple[str, dict[str, str], str | None]] = []
        self.describe = describe

    def __call__(
        self,
        directory: str,
        data: dict[str, str] | None = None,
        *,
        defaults: bool = False,
        vcs_ref: str | None = None,
    ) -> None:
        self.calls.append((directory, dict(data or {}), vcs_ref))
        Path(directory).mkdir(parents=True, exist_ok=True)  # as copier does
        # As copier records it: `git describe --tags --always` of the commit,
        # every answer including those a default gave, and where it came from.
        answers = {
            "_commit": self.describe or DESCRIBE.get(vcs_ref or "", "v5.0.2"),
            "_src_path": TEMPLATE_URL,
            **(data or {}),
            "agentic_max_file_tokens": 10000,
        }
        (Path(directory) / ANSWERS_FILE).write_text(yaml.safe_dump(answers))


def sync(
    fake: FakeRun,
    stamp: FakeStamp,
    tmp_path: Path,
    repo: Repo = APP,
    *,
    dry_run: bool = False,
    ref: str = "v5.0.2",
) -> dict[str, StepReport]:
    reports = repo_steps(
        "o", repo, tmp_path, run=fake, stamp=stamp, template_ref=ref, dry_run=dry_run
    )
    return {report.step: report for report in reports}


def test_an_absent_repo_is_created_and_stamped_as_main_s_first_commit(
    tmp_path: Path,
) -> None:
    fake, stamp = FakeRun(errors={VIEW: NOT_FOUND}), FakeStamp()
    reports = sync(fake, stamp, tmp_path)

    assert reports["exists"].state == "created"
    assert reports["first commit"].state == "stamped"
    commands = fake.commands()
    assert (
        "gh",
        "repo",
        "create",
        "o/app",
        "--private",
        "--description",
        "The app.",
    ) in commands
    checkout = tmp_path / "app"
    assert ("git", "init", "-b", "main", str(checkout)) in commands
    assert stamp.calls == [(str(checkout), APP.answers, TAG_COMMIT)]
    push = next(cmd for cmd in commands if "push" in cmd)
    assert push == ("git", *HELPER, "push", "https://github.com/o/app.git", "main")


def stamp_message(fake: FakeRun) -> str:
    commit = next(cmd for cmd in fake.commands() if cmd[:2] == ("git", "commit"))
    return commit[commit.index("-m") + 1]


def test_a_stamp_at_a_tag_is_made_at_and_names_the_tag_s_full_commit(
    tmp_path: Path,
) -> None:
    fake, stamp = FakeRun(errors={VIEW: NOT_FOUND}), FakeStamp()
    sync(fake, stamp, tmp_path)

    assert [vcs_ref for _, _, vcs_ref in stamp.calls] == [TAG_COMMIT]
    message = stamp_message(fake)
    assert f"Template: {TEMPLATE_URL}\n" in message
    assert "Ref: v5.0.2\n" in message
    assert f"Commit: {TAG_COMMIT} (v5.0.2)\n" in message


def test_a_stamp_between_tags_names_the_full_commit_beside_its_description(
    tmp_path: Path,
) -> None:
    fake, stamp = FakeRun(errors={VIEW: NOT_FOUND}), FakeStamp()
    sync(fake, stamp, tmp_path, ref="main")

    assert [vcs_ref for _, _, vcs_ref in stamp.calls] == [MAIN_COMMIT]
    assert f"Commit: {MAIN_COMMIT} (v5.0.2-3-g1b77b88)\n" in stamp_message(fake)


def test_the_stamp_commit_lists_every_recorded_answer_the_defaults_and_copier(
    tmp_path: Path,
) -> None:
    fake, stamp = FakeRun(errors={VIEW: NOT_FOUND}), FakeStamp()
    sync(fake, stamp, tmp_path)

    message = stamp_message(fake)
    inputs = message.split("\nInputs:\n")[1]
    inputs, answers = inputs.split(f"\nAnswers ({ANSWERS_FILE}):\n")
    assert "agentic_project_name: App" in inputs
    assert "agentic_max_file_tokens" not in inputs
    assert "  agentic_max_file_tokens: 10000\n" in answers
    assert "  agentic_project_name: App\n" in answers
    assert "_commit" not in answers
    assert f"Copier: {copier_version()}, with defaults" in message


def test_a_full_commit_ref_is_stamped_at_as_it_is(tmp_path: Path) -> None:
    fake, stamp = FakeRun(errors={VIEW: NOT_FOUND}), FakeStamp()
    sync(fake, stamp, tmp_path, ref=MAIN_COMMIT)

    assert [vcs_ref for _, _, vcs_ref in stamp.calls] == [MAIN_COMMIT]
    assert not any(cmd[:2] == ("git", "ls-remote") for cmd in fake.commands())


def test_a_ref_the_template_lacks_is_refused_before_the_repo_is_created(
    tmp_path: Path,
) -> None:
    fake = FakeRun(errors={VIEW: NOT_FOUND})
    with pytest.raises(ValueError, match="'v9'"):
        sync(fake, FakeStamp(), tmp_path, ref="v9")
    assert not any(cmd[:3] == ("gh", "repo", "create") for cmd in fake.commands())


def test_a_stamp_copier_made_at_another_commit_is_never_pushed(tmp_path: Path) -> None:
    fake = FakeRun(errors={VIEW: NOT_FOUND})
    reports = sync(fake, FakeStamp(describe="v5.0.2-4-gdeadbee"), tmp_path, ref="main")
    assert reports["first commit"].state == "FAILED"
    assert "v5.0.2-4-gdeadbee" in reports["first commit"].lines[0]
    assert not any("push" in cmd for cmd in fake.commands())


@pytest.mark.parametrize(
    ("refs", "ref", "commit"),
    [
        ({"refs/tags/v1": "a" * 40, "refs/tags/v1^{}": "b" * 40}, "v1", "b" * 40),
        ({"refs/tags/v1": "a" * 40}, "v1", "a" * 40),
        ({"refs/heads/main": "c" * 40}, "main", "c" * 40),
        ({"refs/heads/v1": "c" * 40, "refs/tags/v1": "a" * 40}, "v1", "a" * 40),
        ({}, "d" * 40, "d" * 40),
    ],
)
def test_the_template_ref_resolves_as_git_resolves_it(
    refs: dict[str, str], ref: str, commit: str
) -> None:
    """An annotated tag peels to its commit; a tag wins over a branch of its name."""
    fake = FakeRun()
    fake.template_refs = refs
    assert resolve_template_ref(ref, fake) == commit


def test_a_second_run_changes_nothing(tmp_path: Path) -> None:
    fake = FakeRun({VIEW: "app\n", BRANCHES: "main\n"})
    stamp = FakeStamp()
    reports = sync(fake, stamp, tmp_path)

    assert reports["exists"].state == "exists"
    assert reports["first commit"].state == "present"
    assert stamp.calls == []
    assert all(cmd[:3] in {VIEW, BRANCHES} for cmd in fake.commands())


def test_an_existing_empty_repo_gets_its_stamp(tmp_path: Path) -> None:
    fake, stamp = FakeRun({VIEW: "app\n", BRANCHES: ""}), FakeStamp()
    reports = sync(fake, stamp, tmp_path)

    assert reports["exists"].state == "exists"
    assert reports["first commit"].state == "stamped"
    assert not any(cmd[:3] == ("gh", "repo", "create") for cmd in fake.commands())


def test_a_repo_with_commits_but_no_main_is_reported_never_stamped(
    tmp_path: Path,
) -> None:
    fake, stamp = FakeRun({VIEW: "app\n", BRANCHES: "master\n"}), FakeStamp()
    reports = sync(fake, stamp, tmp_path)

    assert reports["first commit"].state == "MANUAL"
    assert "master" in " ".join(reports["first commit"].lines)
    assert stamp.calls == []


def test_dry_run_reports_every_change_and_makes_none(tmp_path: Path) -> None:
    fake, stamp = FakeRun(errors={VIEW: NOT_FOUND}), FakeStamp()
    reports = sync(fake, stamp, tmp_path, dry_run=True)

    assert reports["exists"].state == "would create"
    assert reports["first commit"].state == "would stamp"
    ls_remote = ("git", "ls-remote", TEMPLATE_URL)
    scopes = ("gh", "api", "--include")
    owner = ("gh", "api", "orgs/o/memberships/principal")
    expected = [VIEW, ls_remote, scopes, USER, owner]
    assert [cmd[:3] for cmd in fake.commands()] == expected
    assert stamp.calls == []


def test_a_plain_entry_is_created_with_a_readme_and_never_stamped(
    tmp_path: Path,
) -> None:
    view = ("gh", "api", "repos/o/notes")
    fake, stamp = FakeRun(errors={view: NOT_FOUND.replace("app", "notes")}), FakeStamp()
    reports = sync(fake, stamp, tmp_path, PLAIN)

    assert reports["exists"].state == "created"
    assert reports["first commit"].state == "not stamped"
    create = next(cmd for cmd in fake.commands() if cmd[:3] == ("gh", "repo", "create"))
    assert "--add-readme" in create
    assert stamp.calls == []


def test_a_forge_error_other_than_not_found_stops_the_run(tmp_path: Path) -> None:
    fake = FakeRun(errors={VIEW: "command failed (exit 1)\nstderr: HTTP 403"})
    reports = sync(fake, FakeStamp(), tmp_path)
    assert list(reports) == ["exists"]
    assert reports["exists"].state == "FAILED"
    assert "stderr: HTTP 403" in reports["exists"].lines


def test_a_lookup_that_names_no_repo_is_refused(tmp_path: Path) -> None:
    """Only the repo's own name proves it exists; anything else fails, not a guess."""
    reports = sync(FakeRun({VIEW: ""}), FakeStamp(), tmp_path)
    assert reports["exists"].state == "FAILED"
    assert "o/app" in reports["exists"].lines[0]


SKIPPED = StepReport("reconcile", "skipped", ["no meta checkout"])


def test_a_fixed_reconcile_report_is_reported_as_it_is(tmp_path: Path) -> None:
    fake = FakeRun(errors={VIEW: NOT_FOUND})
    reports = repo_steps(
        "o",
        APP,
        tmp_path,
        run=fake,
        stamp=FakeStamp(),
        template_ref="v5.0.2",
        reconcile=SKIPPED,
        dry_run=True,
    )
    assert reports[-1] == SKIPPED


def test_the_reconcile_runs_after_the_first_commit(tmp_path: Path) -> None:
    """The rulesets protect main, and the stamp is a direct push to it."""
    events: list[str] = []
    fake, stamp = FakeRun(errors={VIEW: NOT_FOUND}), FakeStamp()

    def reconcile(repo: Repo) -> StepReport:
        events.append(f"reconcile after {len(stamp.calls)} stamp")
        return StepReport("reconcile", "converged")

    repo_steps(
        "o",
        APP,
        tmp_path,
        run=fake,
        stamp=stamp,
        template_ref="v5.0.2",
        reconcile=reconcile,
    )
    assert events == ["reconcile after 1 stamp"]


def test_a_dry_run_does_not_reconcile_a_repo_that_does_not_exist_yet(
    tmp_path: Path,
) -> None:
    """Its reconcilers would find nothing and read that as converged."""
    ran: list[str] = []

    def reconcile(repo: Repo) -> StepReport:
        ran.append(repo.name)
        return StepReport("reconcile", "converged")

    reports = repo_steps(
        "o",
        APP,
        tmp_path,
        run=FakeRun(errors={VIEW: NOT_FOUND}),
        stamp=FakeStamp(),
        template_ref="v5.0.2",
        reconcile=reconcile,
        dry_run=True,
    )
    assert ran == []
    assert reports[-1] == StepReport(
        "reconcile", "would reconcile", ["the repo does not exist yet"]
    )


@pytest.mark.parametrize(
    ("outcomes", "state", "lines"),
    [
        (
            [
                Outcome("settings", 0, []),
                Outcome("rulesets", 0, ["FIXED  app  protect-main"]),
            ],
            "converged",
            ["rulesets: FIXED  app  protect-main"],
        ),
        (
            [
                Outcome("settings", 1, ["MANUAL  install the app"]),
                Outcome("rulesets", 0, []),
            ],
            "MANUAL",
            ["settings: MANUAL  install the app"],
        ),
        (
            [
                Outcome("settings", 1, ["MANUAL  install the app"]),
                Outcome("rulesets", 1, ["DRIFT  app  protect-main (would fix)"]),
            ],
            "DRIFT",
            [
                "settings: MANUAL  install the app",
                "rulesets: DRIFT  app  protect-main (would fix)",
            ],
        ),
        (
            [Outcome("settings", 1, [])],
            "DRIFT",
            ["settings: exit 1 with no DRIFT or MANUAL line"],
        ),
        (
            [
                Outcome("credentials", None, ["skipped: no app"]),
                Outcome("settings", 0, []),
            ],
            "incomplete",
            ["credentials: skipped: no app"],
        ),
    ],
)
def test_the_reconcile_step_follows_the_reconcilers_exits(
    outcomes: list[Outcome], state: str, lines: list[str]
) -> None:
    assert reconcile_report(outcomes) == StepReport("reconcile", state, lines)


def test_the_check_step_skips_a_repo_a_dry_run_found_absent() -> None:
    checked: list[str] = []

    def check(repo: Repo) -> StepReport:
        checked.append(repo.name)
        return StepReport("check", "OK")

    absent = check_step(APP, check, StepReport("exists", "would create"))
    assert absent == StepReport("check", "skipped", ["the repo does not exist yet"])
    assert checked == []
    assert check_step(APP, check, StepReport("exists", "exists")) == StepReport(
        "check", "OK"
    )
    assert checked == ["app"]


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


def test_without_prek_the_stamp_is_never_pushed(tmp_path: Path) -> None:
    """Without prek the template installs no hooks: git commit would check nothing."""
    missing = CommandNotFound("command not found: prek")
    fake = FakeRun(errors={VIEW: NOT_FOUND, PREK: missing})
    reports = sync(fake, FakeStamp(), tmp_path)

    assert reports["first commit"].state == "FAILED"
    assert "prek" in " ".join(reports["first commit"].lines)
    assert not any("push" in cmd for cmd in fake.commands())


def test_a_step_that_fails_is_reported_after_the_steps_already_done(
    tmp_path: Path,
) -> None:
    push = ("git", *HELPER, "push")
    denied = "command failed (exit 128)\nstderr: denied"
    fake = FakeRun(errors={VIEW: NOT_FOUND, push: denied})
    reports = sync(fake, FakeStamp(), tmp_path)

    assert list(reports) == ["exists", "first commit"]
    assert reports["exists"].state == "created"
    assert reports["first commit"].state == "FAILED"
    assert "denied" in " ".join(reports["first commit"].lines)


def test_a_reconcile_that_fails_is_reported_and_nothing_is_checked(
    tmp_path: Path,
) -> None:
    checked: list[str] = []

    def reconcile(repo: Repo) -> StepReport:
        msg = "sync-gh-repo-rulesets.sh for org='o' failed (exit 2): bad conf"
        raise RuntimeError(msg)

    def check(repo: Repo) -> StepReport:
        checked.append(repo.name)
        return StepReport("check", "OK")

    reports = repo_steps(
        "o",
        APP,
        tmp_path,
        run=FakeRun({VIEW: "app\n", BRANCHES: "main\n"}),
        stamp=FakeStamp(),
        template_ref="v5.0.2",
        reconcile=reconcile,
        check=check,
    )
    assert (reports[-1].step, reports[-1].state) == ("reconcile", "FAILED")
    assert "bad conf" in reports[-1].lines[0]
    assert checked == []


def test_a_dry_run_says_an_unseen_repo_may_be_private_not_only_absent(
    tmp_path: Path,
) -> None:
    """The forge answers 404 for a private repository the caller cannot read."""
    fake = FakeRun({USER: "helper-bot\n"}, errors={VIEW: NOT_FOUND})
    reports = sync(fake, FakeStamp(), tmp_path, dry_run=True)

    assert reports["exists"] == StepReport(
        "exists",
        "would create",
        ["not visible to helper-bot: absent, or private and unreadable"],
    )


def test_a_create_refused_because_the_name_exists_says_so(tmp_path: Path) -> None:
    taken = "command failed (exit 1)\nstderr: Name already exists on this account"
    fake = FakeRun({USER: "helper-bot\n"}, errors={VIEW: NOT_FOUND, CREATE: taken})
    reports = sync(fake, FakeStamp(), tmp_path)

    assert list(reports) == ["exists"]
    assert reports["exists"].state == "FAILED"
    first = reports["exists"].lines[0]
    assert "o/app exists" in first
    assert "helper-bot cannot see it" in first


@pytest.mark.parametrize(
    "refusal",
    [
        "stderr: HTTP 403: Resource not accessible by integration",
        "stderr: GraphQL: helper-bot does not have the correct permissions"
        " to execute `CreateRepository` (createRepository)",
        "stderr: HTTP 422: Visibility can't be private: insufficient permissions",
    ],
)
def test_a_caller_who_may_not_create_repos_gets_a_manual_step_naming_the_owner(
    tmp_path: Path, refusal: str
) -> None:
    fake = FakeRun(
        {USER: "helper-bot\n"},
        errors={VIEW: NOT_FOUND, CREATE: f"command failed (exit 1)\n{refusal}"},
    )
    stamp = FakeStamp()
    reports = sync(fake, stamp, tmp_path)

    assert list(reports) == ["exists"]
    assert reports["exists"].state == "MANUAL"
    line = reports["exists"].lines[0]
    assert "helper-bot may not create repositories under o" in line
    assert "an owner of o creates o/app" in line
    assert stamp.calls == []


def test_a_repo_left_to_its_owner_is_not_checked() -> None:
    manual = StepReport("exists", "MANUAL", ["an owner of o creates o/app"])
    report = check_step(APP, lambda repo: StepReport("check", "OK"), manual)
    assert report == StepReport("check", "skipped", ["the repo does not exist yet"])


def test_a_reconcile_with_a_skipped_reconciler_is_incomplete_never_converged() -> None:
    skipped = Outcome("credentials", None, ["skipped: no release-bot app given"])
    report = reconcile_report([Outcome("settings", 0, []), skipped])
    assert report.state == "incomplete"
    assert report.lines == ["credentials: skipped: no release-bot app given"]
    drift = Outcome("rulesets", 1, ["DRIFT  app  protect-main"])
    assert reconcile_report([drift, skipped]).state == "DRIFT"


def test_a_dry_run_names_the_commit_the_ref_resolves_to(tmp_path: Path) -> None:
    fake = FakeRun(errors={VIEW: NOT_FOUND})
    reports = sync(fake, FakeStamp(), tmp_path, dry_run=True)

    assert reports["first commit"] == StepReport(
        "first commit", "would stamp", [f"at v5.0.2, commit {TAG_COMMIT}"]
    )
    assert not any(cmd[:3] == CREATE for cmd in fake.commands())


def test_a_dry_run_for_an_absent_repo_says_what_reconcile_and_check_need(
    tmp_path: Path,
) -> None:
    reports = repo_steps(
        "o",
        APP,
        tmp_path,
        run=FakeRun(errors={VIEW: NOT_FOUND}),
        stamp=FakeStamp(),
        template_ref="v5.0.2",
        dry_run=True,
        reconcile=lambda repo: StepReport("reconcile", "converged"),
        check=lambda repo: StepReport("check", "OK"),
        reconcile_needs=lambda repo: [f"needs a secret for {repo.name}"],
        check_needs=lambda repo: [f"will require {repo.name} to be private"],
    )
    by_step = {report.step: report for report in reports}
    assert by_step["reconcile"].lines == [
        "the repo does not exist yet",
        "needs a secret for app",
    ]
    assert by_step["check"].lines == [
        "the repo does not exist yet",
        "will require app to be private",
    ]
