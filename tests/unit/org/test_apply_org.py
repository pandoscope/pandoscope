"""``apply org``: the only org command that writes to live (#96)."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from pandoscope.cli import build_parser
from pandoscope.org import orgsnapshot, snapshot
from pandoscope.org.forge import run as local_git
from pandoscope.org.orgrun import CreateBot
from pandoscope.org.orgverbs import run_apply_org

from .forgefake import LiveRepo
from .metafixture import (
    AGENT_KEY,
    ORG_YML,
    commit_all,
    git,
    make_meta,
    open_config_pull,
)
from .orgfake import ORG_SECTION, OrgForge
from .synchelp import BEFORE, UPDATED, material
from .test_apply import stamp_answers
from .test_status_org import fresh, status

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def parsed(meta: Path, *flags: str) -> argparse.Namespace:
    return build_parser().parse_args(["apply", "org", "--meta", str(meta), *flags])


class Bot:
    """The release bot's flow, as the owner would run it in the browser."""

    def __init__(self, forge: OrgForge) -> None:
        self.forge = forge
        self.writes_before: int | None = None
        self.permissions: dict[str, str] | None = None

    def __call__(
        self, org: str, name: str, secrets: Path, permissions: dict[str, str]
    ) -> dict[str, Any]:
        self.writes_before = len(self.forge.writes())
        self.permissions = permissions
        (secrets / "RELEASE_BOT_PRIVATE_KEY.pem").write_text("-----KEY-----\n")
        return {"org": org, "slug": name.lower(), "app_id": 7, "client_id": "Iv1.ab"}


def ready(meta: Path) -> None:
    """Fill LABELS_TOKEN and PUSH_BLOCKLIST, and sign."""
    secrets = meta / ".secrets"
    (secrets / "LABELS_TOKEN").write_text("t\n")
    (secrets / "PUSH_BLOCKLIST").write_text("a|b\n")
    key = secrets / "agent_signing.pub"
    key.write_text(f"{AGENT_KEY}\n")
    (secrets / "agent.gitconfig").write_text(
        f"[gpg]\n\tformat = ssh\n[user]\n\tsigningkey = {key}\n"
    )


def apply(
    meta: Path,
    forge: OrgForge,
    capsys: pytest.CaptureFixture[str],
    *,
    answer: str | None = "yes",
    bot: CreateBot | None = None,
) -> tuple[int, list[str]]:
    capsys.readouterr()
    code = run_apply_org(
        parsed(meta, "--workdir", str(meta.parent / "work")),
        run=forge,
        git=local_git,
        stamp_with=stamp_answers,
        ask=None if answer is None else (lambda _: answer),
        create_bot=bot or Bot(forge),
        now=lambda: NOW,
    )
    return code, capsys.readouterr().out.splitlines()


def test_the_cli_parses_apply_org() -> None:
    args = parsed(Path("cfg"), "--as", "principal", "--json")
    assert (args.command, args.kind, args.as_login, args.json) == (
        "apply",
        "org",
        "principal",
        True,
    )


def test_without_a_terminal_the_bootstrap_shows_its_plan_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)
    ready(meta)

    code, lines = apply(meta, forge, capsys, answer=None)

    assert code == 1
    assert lines[1].startswith(f"o: bootstrap from {meta}, which is no git checkout")
    assert "no pull-request checks" in lines[1]
    assert "with .github/workflows/snapshot.yml, the snapshot check" in lines[1]
    assert "'pandoscope snapshot', which runs pandoscope at " in lines[1]
    assert lines[-1].startswith("APPROVAL o: approval needed")
    assert forge.writes() == []


def test_the_bootstrap_creates_meta_first_then_commits_the_config_as_the_agent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)
    ready(meta)
    (meta / ".secrets" / "PUSH_BLOCKLIST").write_text("")
    bot = Bot(forge)

    code, lines = apply(meta, forge, capsys, bot=bot)

    text = "\n".join(lines)
    # The release bot comes first among the writes (ruling 3).
    assert bot.writes_before == 0
    created = [cmd[3] for cmd in forge.writes() if cmd[:3] == ("gh", "repo", "create")]
    assert created[0] == "o/meta"
    assert set(created) == {f"o/{r}" for r in ORG_REPOS}
    # Every commit is the agent's, signed; nothing under .secrets is committed.
    assert forge.commits
    assert all("user.name=helper-bot" in cmd and "-S" in cmd for cmd in forge.commits)
    added = [cmd for cmd in forge.calls if cmd[:3] == ("git", "add", "--")]
    assert any("org.yml" in cmd and ".gitignore" in cmd for cmd in added)
    assert all(not any(arg.startswith(".secrets") for arg in cmd) for cmd in added)
    stamp_dir = tmp_path / "work" / "stamps" / "meta"
    assert (stamp_dir / "org.yml").is_file()
    assert ".secrets/" in (stamp_dir / ".gitignore").read_text().splitlines()
    # The config commit gives meta its snapshot check.
    workflow = ".github/workflows/snapshot.yml"
    assert any(workflow in cmd and "org.yml" in cmd for cmd in added)
    assert "pandoscope status snapshot --meta ." in (stamp_dir / workflow).read_text()
    assert (stamp_dir / "snapshot" / "org.yml").is_file()
    # The release bot and the board are recorded in org.yml.
    section = yaml.safe_load((meta / "org.yml").read_text())["org_settings"]
    assert section["release_bot"]["slug"] == "o-release-bot"
    assert section["release_bot"]["client_id"] == "Iv1.ab"
    assert section["board"]["url"] == "https://github.com/orgs/o/projects/1"
    assert forge.org_variables["PROJECT_BOARD_URL"] == section["board"]["url"]
    assert forge.org_variables["RELEASE_BOT_CLIENT_ID"] == "Iv1.ab"
    assert "LABELS_TOKEN" in forge.org_secrets
    # Ruling 4: the empty secret file stops nothing, is said once, and exits 1.
    said = [line for line in lines if "PUSH_BLOCKLIST" in line]
    assert len(said) == 1, said
    assert said[0].startswith("MISSING  o secrets PUSH_BLOCKLIST")
    assert "PUSH_BLOCKLIST" not in forge.org_secrets
    assert code == 1
    assert "this plan makes" in text
    assert "DONE     o/meta config: committed org.yml, .gitignore" in text
    assert "next: the config lives in https://github.com/o/meta.git" in text
    # The clone as the account the run acted as, whichever gh has active.
    clone = (
        "GH_TOKEN=$(gh auth token --user principal) git -c credential.helper="
        " -c 'credential.helper=!gh auth git-credential'"
        f" clone https://github.com/o/meta.git {meta}-clone"
        f" && mv {meta}/.secrets {meta}-clone/`"
    )
    assert clone in text
    assert (meta / "snapshot" / "lean.yml").is_file()
    # pandoscope's own reconcilers placed what org.yml declares: a private
    # repository's own copies, the merge bot's switch where it merges only.
    lean, waybill = forge.repos["lean"], forge.repos["waybill"]
    assert lean.settings == {"allow_auto_merge": True, "has_wiki": False}
    assert lean.variables["BOT_MERGE_ENABLED"] == "true"
    assert "BOT_MERGE_ENABLED" not in waybill.variables
    assert {"LABELS_TOKEN", "RELEASE_BOT_PRIVATE_KEY"} <= set(lean.secrets)


@pytest.mark.xfail(strict=True)
def test_status_and_apply_name_no_project_board_token_for_a_new_org(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No stamped workflow reads it (#216)."""
    meta, forge = fresh(tmp_path)
    ready(meta)

    _, stood = status(meta, forge, capsys)
    _, applied = apply(meta, forge, capsys)

    assert [line for line in stood + applied if "PROJECT_BOARD_TOKEN" in line] == []
    assert "PROJECT_BOARD_TOKEN" not in forge.org_secrets


def test_a_refusal_s_reason_stands_under_the_first_lines_before_the_plan(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 2 of the second real run of #96: the reason came last, after the plan."""
    meta, forge = fresh(tmp_path)
    ready(meta)
    (meta / ".secrets" / "agent.gitconfig").unlink()

    code, lines = apply(meta, forge, capsys)

    assert code == 1
    assert lines[3] == "refused:"
    assert lines[4].startswith("o: refused before any write: apply signs")
    assert "agent.gitconfig is missing" in lines[4]
    assert lines[5] == "plan:"
    assert any(line.startswith("CHANGE   o/meta exists") for line in lines[6:])
    assert forge.writes() == []


ORG_REPOS = (
    "meta",
    "lean",
    "session-memory",
    "decision-memory",
    "evidence-memory",
    "waybill",
)


def test_a_bootstrap_whose_org_holds_its_config_already_is_refused(
    tmp_path: Path,
) -> None:
    meta, forge = fresh(tmp_path)
    forge.repos["meta"] = LiveRepo("meta", private=True, description="Org config.")
    forge.files["o/meta/org.yml"] = "org: o\n"

    with pytest.raises(ValueError, match=r"holds org\.yml already, so") as error:
        run_apply_org(parsed(meta), run=forge, git=local_git, ask=lambda _: "yes")

    assert "clone https://github.com/o/meta.git" in str(error.value)
    assert "GH_TOKEN=$(gh auth token --user principal) git" in str(error.value)
    assert forge.writes() == []


def checkout(tmp_path: Path, forge: OrgForge, org_section: str = ORG_SECTION) -> Path:
    """A committed config of org o with its org section and a recorded board."""
    section = org_section.replace(
        "    title: o\n",
        "    title: o\n    url: https://github.com/orgs/o/projects/1\n",
    )
    meta = make_meta(tmp_path, ORG_YML.replace("repos:\n", section + "repos:\n"))
    forge.org_variables.update(
        {
            "PROJECT_BOARD_URL": "https://github.com/orgs/o/projects/1",
            "LABELS_SYNC_ENABLED": "true",
        }
    )
    forge.org_secrets["LABELS_TOKEN"] = UPDATED
    # The file was changed before the forge's copy: nothing to replace.
    material(meta / ".secrets" / "LABELS_TOKEN", BEFORE, "t\n")
    forge.apps = ["o-release-bot"]
    for name in ("meta", "waybill", "lean"):
        forge.repos[name] = LiveRepo(name, private=True, description="x")
        forge.repos[name].branches = ["main"]
        forge.hold_stamp(name)
    return meta


def test_drift_anywhere_in_the_org_refuses_before_any_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = checkout(tmp_path, forge)
    taken = {"by": "apply", "at": "2026-12-08T10:00:00Z"}
    orgsnapshot.write(meta, "o", orgsnapshot.take("o", forge), taken)
    for name in ("meta", "waybill", "lean"):
        forge.repos[name].variables["LABELS_SYNC_ENABLED"] = "true"
        snapshot.write(meta, name, snapshot.take("o", name, forge), taken)
    commit_all(meta, "chore(snapshot): org o")
    open_config_pull(meta, forge)
    forge.repos["waybill"].variables["LABELS_SYNC_ENABLED"] = "false"
    forge.calls.clear()

    code, lines = apply(meta, forge, capsys)

    assert code == 1, lines
    assert "refused:" in lines
    assert any(
        line.startswith("DRIFT    o/waybill variables LABELS_SYNC_ENABLED")
        for line in lines
    )
    assert "refused before any write" in "\n".join(lines)
    assert forge.writes() == []
    held = yaml.safe_load((meta / "snapshot" / "waybill.yml").read_text())
    assert held["variables"]["LABELS_SYNC_ENABLED"] == "false"


def test_a_variable_the_forge_drops_is_never_done(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Ruling 5: every write is read back."""
    forge = OrgForge()
    meta = checkout(tmp_path, forge)
    del forge.org_variables["LABELS_SYNC_ENABLED"]
    forge.dropped = {"LABELS_SYNC_ENABLED"}
    open_config_pull(meta, forge)

    code, lines = apply(meta, forge, capsys)

    said = [line for line in lines if "o variables LABELS_SYNC_ENABLED" in line]
    assert said[-1].startswith("DRIFT    o variables LABELS_SYNC_ENABLED: set to true")
    assert "not taken" in said[-1]
    assert code == 1


def test_a_repository_variable_the_forge_drops_is_never_done(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 1 of the sonnet review of #130: per-repo writes are read back too."""
    forge = OrgForge()
    meta = checkout(tmp_path, forge)
    forge.dropped_repo = {("lean", "BOT_MERGE_ENABLED")}
    open_config_pull(meta, forge)

    code, lines = apply(meta, forge, capsys)

    said = [line for line in lines if "lean var BOT_MERGE_ENABLED" in line]
    assert said, lines
    assert not any(line.startswith("DONE") for line in said), said
    assert said[-1].startswith("DRIFT    o/lean reconcile: credentials: FIXED")
    assert "not taken" in said[-1]
    assert code == 1


def test_a_run_from_a_config_pull_request_commits_its_snapshots_onto_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = checkout(tmp_path, forge)
    open_config_pull(meta, forge)

    code, lines = apply(meta, forge, capsys)

    text = "\n".join(lines)
    assert lines[1].startswith("o: applies config ")
    assert (
        "branch config-lean of pull request https://github.com/o/meta/pull/1"
        in (lines[1])
    )
    assert "the snapshot is ready to commit onto config-lean" in text
    assert (meta / "snapshot" / "org.yml").is_file()
    assert code in (0, 1)


def test_the_result_says_each_limit_of_the_plan_once_as_the_plan_does(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 6 of the second real run of #96: a NOTE per repository, twice each."""
    meta, forge = fresh(tmp_path)
    ready(meta)

    _, lines = apply(meta, forge, capsys)

    result = lines[lines.index("result:") + 1 :]
    per_repo = [
        line for line in result if line.startswith("NOTE     o/") and "plan" in line
    ]
    assert per_repo == []
    folded = [line for line in result if line.startswith("NOTE     o plan limits")]
    assert folded, result
    assert len(folded) == len(set(folded))
    assert all("on meta, lean," in line for line in folded)


def test_a_run_that_creates_the_release_bot_sets_its_key_at_org_level_too(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 8 of the second real run of #96: only the repositories got a copy."""
    meta, forge = fresh(tmp_path)
    ready(meta)

    _, lines = apply(meta, forge, capsys)

    assert "RELEASE_BOT_PRIVATE_KEY" in forge.org_secrets
    key = ".secrets/RELEASE_BOT_PRIVATE_KEY.pem"
    assert f"DONE     o secrets RELEASE_BOT_PRIVATE_KEY: set from {key}" in lines
    # The material goes on stdin, never on the command line.
    sets = [cmd for cmd in forge.calls if "RELEASE_BOT_PRIVATE_KEY" in cmd]
    assert sets
    assert all("-----KEY-----" not in " ".join(cmd) for cmd in forge.calls)


def test_red_checks_refuse_first_and_name_no_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The third real run of #96: the gate's reason stood last; and no --force here."""
    forge = OrgForge()
    meta = checkout(tmp_path, forge)
    open_config_pull(meta, forge, checks={"lint": "failure", "tests": "success"})

    code, lines = apply(meta, forge, capsys)

    assert code == 1
    assert lines[3] == "refused:"
    assert lines[4].startswith("APPROVAL o: not every check on the head")
    assert "lint (failure)" in lines[4]
    assert lines[5] == "plan:"
    assert all("--force" not in line for line in lines)
    assert forge.writes() == []


def test_a_branch_without_a_pull_request_is_refused_first(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = checkout(tmp_path, forge)
    git(meta, "switch", "-q", "-c", "config-lean")
    forge.default_head = git(meta, "rev-parse", "origin/main")

    code, lines = apply(meta, forge, capsys)

    assert code == 1
    assert lines[3] == "refused:"
    assert lines[4].startswith(
        "APPROVAL o: no open pull request of o/meta for branch config-lean"
    )
    assert lines[5] == "plan:"
    assert forge.writes() == []


def on_main(tmp_path: Path, forge: OrgForge) -> Path:
    """A clone of meta on main, as the forge's main holds it: no snapshot committed."""
    meta = checkout(tmp_path, forge)
    forge.default_head = git(meta, "rev-parse", "HEAD")
    return meta


def test_a_run_from_main_without_a_snapshot_finishes_the_bootstrap(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The third real run of #96: no pull request could go on from main."""
    forge = OrgForge()
    meta = on_main(tmp_path, forge)

    code, lines = apply(meta, forge, capsys)

    text = "\n".join(lines)
    assert lines[1].startswith("o: finishes the bootstrap: no snapshot is committed")
    assert "approved at this terminal only, with no pull-request checks" in lines[1]
    assert "CHANGE   o bootstrap: would commit the first snapshots to main" in text
    # A meta of a bootstrap before the snapshot check: said, with the remedy.
    assert "MANUAL   o snapshot check: o/meta holds no snapshot check" in text
    assert "APPROVAL" not in text
    # No pull request's checks are read.
    assert not any("check-runs" in " ".join(cmd) for cmd in forge.calls)
    # The snapshots are the agent's signed commit, pushed to main.
    assert any("org.yml" in cmd and "snapshot" in cmd for cmd in forge.calls)
    assert all("user.name=helper-bot" in cmd and "-S" in cmd for cmd in forge.commits)
    pushes = [cmd for cmd in forge.writes() if cmd[0] == "git"]
    assert pushes[-1][-2:] == ("https://github.com/o/meta.git", "HEAD:main")
    assert "DONE     o/meta snapshot: committed the first snapshots onto main" in text
    assert (meta / "snapshot" / "org.yml").is_file()
    assert code in (0, 1)


def test_finishing_the_bootstrap_is_approved_at_a_terminal_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = on_main(tmp_path, forge)
    forge.calls.clear()

    code, lines = apply(meta, forge, capsys, answer=None)

    assert code == 1
    assert lines[-1].startswith("APPROVAL o: approval needed")
    assert forge.writes() == []


def test_a_main_ahead_of_the_forge_s_does_not_finish_the_bootstrap(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its config would go to live unchecked; only the forge's config may."""
    forge = OrgForge()
    meta = on_main(tmp_path, forge)
    (meta / "org.yml").write_text((meta / "org.yml").read_text() + "# local\n")
    commit_all(meta, "chore: a local change")

    with pytest.raises(ValueError, match="holds commits the forge's main lacks"):
        apply(meta, forge, capsys)

    assert forge.writes() == []


def test_once_a_snapshot_is_committed_main_takes_the_normal_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = checkout(tmp_path, forge)
    taken = {"by": "apply", "at": "2026-12-08T10:00:00Z"}
    orgsnapshot.write(meta, "o", orgsnapshot.take("o", forge), taken)
    for name in ("meta", "waybill", "lean"):
        snapshot.write(meta, name, snapshot.take("o", name, forge), taken)
    commit_all(meta, "chore(snapshot): org o")
    git(meta, "push", "-q", "origin", "main")
    forge.default_head = git(meta, "rev-parse", "HEAD")

    code, lines = apply(meta, forge, capsys)

    assert code == 1
    assert lines[1].startswith("o: applies config ")
    assert lines[4].startswith(
        "APPROVAL o: no open pull request of o/meta for branch main"
    )
    assert forge.writes() == []


def test_a_run_that_creates_the_board_needs_the_project_scope_before_any_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 7 of the sonnet review of #130: gh project create failed after writes."""
    meta, forge = fresh(tmp_path)
    ready(meta)
    forge.scopes = ["repo", "admin:org", "workflow"]
    bot = Bot(forge)

    with pytest.raises(ValueError, match="lacks project, which apply org needs"):
        apply(meta, forge, capsys, bot=bot)

    assert bot.writes_before is None
    assert forge.writes() == []


def test_the_first_lines_name_the_orgs_plan_and_protection_also_on_a_refusal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 6 of the sonnet review of #130: no line of apply org named the plan."""
    meta, forge = fresh(tmp_path)
    ready(meta)
    (meta / ".secrets" / "agent.gitconfig").unlink()

    code, lines = apply(meta, forge, capsys)

    assert code == 1
    assert lines[2] == (
        f"o: plan free; protection merge-bot (chosen for plan free); config {meta}"
        " (not committed yet)"
    )
    assert lines[3] == "refused:"


@pytest.mark.parametrize("where", ["org", "repository"])
def test_drift_in_what_apply_would_not_write_refuses_too(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], where: str
) -> None:
    """Finding 0 of the sonnet review of #130: ruling 6 is strict, not only managed."""
    forge = OrgForge()
    meta = checkout(tmp_path, forge)
    forge.org_variables["EXTRA"] = "1"
    forge.repos["waybill"].variables["UNDECLARED"] = "1"
    taken = {"by": "apply", "at": "2026-12-08T10:00:00Z"}
    orgsnapshot.write(meta, "o", orgsnapshot.take("o", forge), taken)
    for name in ("meta", "waybill", "lean"):
        snapshot.write(meta, name, snapshot.take("o", name, forge), taken)
    commit_all(meta, "chore(snapshot): org o")
    open_config_pull(meta, forge)
    if where == "org":
        forge.org_variables["EXTRA"] = "2"
        drifted = "DRIFT    o variables EXTRA"
    else:
        forge.repos["waybill"].variables["UNDECLARED"] = "2"
        drifted = "DRIFT    o/waybill variables UNDECLARED"
    forge.calls.clear()

    code, lines = apply(meta, forge, capsys)

    assert code == 1, lines
    assert "refused:" in lines
    assert any(line.startswith(drifted) for line in lines), lines
    assert forge.writes() == []
