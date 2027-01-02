"""``status org``: how a whole org stands; it changes nothing, anywhere (#96)."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from pandoscope.cli import build_parser
from pandoscope.org import orgsnapshot
from pandoscope.org.forge import run as local_git
from pandoscope.org.member import uncommitted
from pandoscope.org.orgverbs import run_init_org, run_status_org
from pandoscope.org.snapshotflow import WORKFLOW, tool_pin, workflow_text

from .forgefake import LiveRepo
from .metafixture import ORG_YML, commit_all, make_meta
from .orgfake import ORG_SECTION, OrgForge
from .test_init_org import FLAGS
from .test_init_org import parsed as init_parsed


def parsed(meta: Path, *flags: str) -> argparse.Namespace:
    return build_parser().parse_args(["status", "org", "--meta", str(meta), *flags])


def tree(root: Path) -> dict[str, bytes]:
    """Every file under ``root`` with its content: what a run must leave alone."""
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and ".git" not in path.parts
    }


def fresh(tmp_path: Path, *flags: str) -> tuple[Path, OrgForge]:
    """The directory ``init org`` wrote, before anything exists on the forge."""
    meta, forge = tmp_path / "meta", OrgForge()
    given = [*FLAGS, *flags]
    assert run_init_org(init_parsed(meta, *given), run=forge, confirm=lambda: True) == 0
    return meta, forge


def status(
    meta: Path, forge: OrgForge, capsys: pytest.CaptureFixture[str], *flags: str
) -> tuple[int, list[str]]:
    capsys.readouterr()
    code = run_status_org(parsed(meta, *flags), run=forge, git=local_git)
    return code, capsys.readouterr().out.splitlines()


def test_a_fresh_org_names_its_plan_first_and_what_apply_would_do(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)
    before = tree(meta)

    code, lines = status(meta, forge, capsys)

    assert code == 1
    assert lines[0].startswith("acting as principal (gh); commits carry helper-bot")
    assert lines[1].startswith(
        "o: plan free; protection merge-bot (chosen for plan free)"
    )
    assert lines[1].endswith("grade: verified")
    text = "\n".join(lines)
    assert "OK       o plan: on plan free" in text
    assert "OK       o protection: the merge-bot workflow protects main" in text
    assert "CHANGE   o release bot: would create the GitHub App o-release-bot" in text
    assert "CHANGE   o board: would create the board 'o'" in text
    for name in ("meta", "lean", "session-memory", "waybill"):
        assert f"CHANGE   o/{name} exists: would create" in text
    assert "exists exists" not in text
    assert forge.writes() == []
    assert tree(meta) == before


def test_each_empty_secret_file_is_listed_once_by_path_and_directory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)

    _, lines = status(meta, forge, capsys)

    for name in ("LABELS_TOKEN", "PUSH_BLOCKLIST"):
        said = [line for line in lines if name in line]
        assert len(said) == 1, said
        assert said[0].startswith(f"MISSING  o secrets {name}: file {name} is empty")
        assert "in the secrets directory .secrets;" in said[0]
        assert f"put its material into .secrets/{name}" in said[0]

    (meta / ".secrets" / "PUSH_BLOCKLIST").write_text("a|b\n")
    _, lines = status(meta, forge, capsys)

    assert "CHANGE   o secrets PUSH_BLOCKLIST: would set from" in "\n".join(lines)


def test_rulesets_on_the_free_plan_with_private_repositories_are_unsupported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)
    text = (meta / "org.yml").read_text()
    (meta / "org.yml").write_text(
        text.replace("protection: merge-bot", "protection: rulesets")
    )

    code, lines = status(meta, forge, capsys)

    said = next(line for line in lines if line.startswith("MANUAL   o protection"))
    assert "unsupported: protection rulesets needs rulesets on meta, lean," in said
    assert "plan free holds none on a private repository" in said
    assert code == 1


def test_a_plan_other_than_the_recorded_one_asks_to_check_the_choice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)
    forge.plan = "team"

    _, lines = status(meta, forge, capsys)

    assert lines[1].startswith(
        "o: plan team; protection merge-bot (chosen for plan free)"
    )
    said = next(line for line in lines if line.startswith("MANUAL   o plan"))
    assert "o is on plan team" in said
    assert "record plan team in org.yml" in said


def config_checkout(
    tmp_path: Path, forge: OrgForge, section: str = ORG_SECTION
) -> Path:
    """A committed config of org o, with the org section, and lean on the forge."""
    meta = make_meta(tmp_path, ORG_YML.replace("repos:\n", section + "repos:\n"))
    forge.repos["lean"] = LiveRepo("lean", private=True, description="A trial project.")
    forge.repos["lean"].branches = ["main"]
    forge.hold_stamp("lean")
    return meta


def test_the_reconcilers_run_dry_on_the_org_file_and_write_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)
    before = tree(meta)

    _, lines = status(meta, forge, capsys)

    assert (
        "CHANGE   o/lean reconcile: settings: DRIFT   lean has_wiki: true,"
        " declared false (would fix)"
    ) in lines
    assert (
        "CHANGE   o/lean reconcile: credentials: DRIFT   lean var BOT_MERGE_ENABLED:"
        " missing (would fix)"
    ) in lines
    assert tree(meta) == before
    assert uncommitted(meta, local_git) == []
    assert forge.writes() == []


def test_drift_of_the_org_from_its_committed_snapshot_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)
    forge.org_variables["LABELS_SYNC_ENABLED"] = "true"
    observed = orgsnapshot.take("o", forge)
    orgsnapshot.write(meta, "o", observed, {"by": "apply", "at": "2026-12-08T10:00Z"})
    commit_all(meta, "chore(snapshot): org o")
    forge.org_variables["LABELS_SYNC_ENABLED"] = "false"
    forge.org_variables["STRAY"] = "1"

    code, lines = status(meta, forge, capsys)

    text = "\n".join(lines)
    assert (
        "DRIFT    o variables LABELS_SYNC_ENABLED:"
        " the snapshot has true, live has false" in text
    )
    assert "NOTE     o variables STRAY: the snapshot has None, live has 1" in text
    assert "MANUAL   o variables STRAY: on the forge, not declared in org.yml" in text
    assert code == 1


def test_another_of_gh_s_accounts_acts_with_its_own_token(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)
    forge.accounts = [("someone", True), ("principal", False)]
    tokens: list[str] = []

    def as_token(token: str) -> OrgForge:
        tokens.append(token)
        return forge

    capsys.readouterr()
    run_status_org(
        parsed(meta, "--as", "principal"), run=forge, git=local_git, as_token=as_token
    )

    assert tokens == ["token-of-principal"]
    assert capsys.readouterr().out.startswith("acting as principal (gh)")


def test_several_accounts_and_no_terminal_are_refused_naming_as(
    tmp_path: Path,
) -> None:
    meta, forge = fresh(tmp_path)
    forge.accounts = [("principal", True), ("someone", False)]

    with pytest.raises(ValueError, match="pass --as LOGIN") as error:
        run_status_org(parsed(meta), run=forge, git=local_git)

    assert "principal (active), someone" in str(error.value)


def test_a_token_without_the_scopes_is_refused_with_the_remedy(tmp_path: Path) -> None:
    meta, forge = fresh(tmp_path)
    forge.scopes = ["repo"]

    with pytest.raises(ValueError, match="lacks admin:org") as error:
        run_status_org(parsed(meta), run=forge, git=local_git)

    assert "gh auth refresh -h github.com -s admin:org" in str(error.value)


def test_a_refused_read_of_the_org_is_unread_and_not_verified(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)
    forge.refused_org = {"actions/secrets"}

    code, lines = status(meta, forge, capsys)

    assert "not read: secrets" in lines[1]
    assert lines[1].endswith("grade: not verified")
    assert code == 1


def test_json_prints_one_record_per_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)

    _, lines = status(meta, forge, capsys, "--json")

    records = [json.loads(line) for line in lines]
    assert records[0]["text"].startswith("acting as principal")
    assert {record["who"] for record in records} >= {"owner", "nobody"}


def test_a_failed_read_after_the_checks_is_one_error_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)
    calls: list[Sequence[str]] = []

    def failing(cmd: Sequence[str], cwd: Path | None = None) -> str:
        calls.append(cmd)
        if "orgs/o/repos?per_page=100" in cmd:
            msg = "command failed (exit 1): gh api orgs/o/repos"
            msg += "\nstderr: Server Error (HTTP 500)"
            raise RuntimeError(msg)
        return forge(cmd, cwd)

    with pytest.raises(RuntimeError) as error:
        run_status_org(parsed(meta), run=failing, git=local_git)

    assert str(error.value) == (
        "gh api orgs/o/repos was refused: Server Error (HTTP 500);"
        " act as an owner of o with a token that may read it"
    )


def test_an_org_file_without_its_org_section_points_at_init_org(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)

    with pytest.raises(ValueError, match="has no org_settings"):
        run_status_org(parsed(meta), run=OrgForge(), git=local_git)


def test_an_installed_but_unrecorded_release_bot_is_manual_and_its_key_not_extra(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The trial of #96: the old `org release-bot` had made the app and its key."""
    meta, forge = fresh(tmp_path)
    forge.apps = ["o-release-bot"]
    forge.org_secrets["RELEASE_BOT_PRIVATE_KEY"] = "2026-12-08T00:00:00Z"

    _, lines = status(meta, forge, capsys)

    text = "\n".join(lines)
    bot = [line for line in lines if " release bot:" in line]
    assert len(bot) == 1, bot
    assert bot[0].startswith("MANUAL   o release bot: the GitHub App o-release-bot")
    assert "would create" not in bot[0]
    assert "RELEASE_BOT_PRIVATE_KEY: on the forge, not declared" not in text


def test_a_first_run_without_any_snapshot_is_no_drift(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 3 of the real run of #96: a repository says "no snapshot yet" once."""
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)

    _, lines = status(meta, forge, capsys)

    text = "\n".join(lines)
    assert "created outside the tool" not in text
    said = [line for line in lines if line.startswith("o/lean snapshot")]
    assert said == ["o/lean snapshot: no snapshot yet: apply writes the first"]
    assert (
        "o snapshot: no snapshot/org.yml is committed: apply writes the first" in text
    )


def test_a_first_commit_that_is_not_the_agents_signed_stamp_is_a_note(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 4 of the real run of #96: "not stamped again" hid who made main."""
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)
    forge.first_commits["lean"] = ("principal", False)

    _, lines = status(meta, forge, capsys)

    said = [line for line in lines if line.startswith("NOTE     o/lean first commit")]
    assert len(said) == 1, said
    assert "is by principal, unverified: not helper-bot's signed stamp" in said[0]


def test_the_agents_signed_stamp_as_first_commit_says_nothing_more(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)

    _, lines = status(meta, forge, capsys)

    assert not [line for line in lines if line.startswith("NOTE     o/lean first")]


def test_the_plans_limits_are_said_once_for_the_org(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 5 of the real run of #96: not once per repository."""
    meta, forge = fresh(tmp_path)

    _, lines = status(meta, forge, capsys)

    limits = [line for line in lines if "a limit of the plan" in line]
    assert limits, lines
    assert all(line.startswith("NOTE     o plan limits: on ") for line in limits)
    assert len(limits) == len(set(limits))
    first_repo = next(
        i for i, line in enumerate(lines) if line[9:].startswith("o/meta ")
    )
    assert all(lines.index(line) < first_repo for line in limits)


def test_a_config_repository_without_the_snapshot_check_is_manual(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The third real run of #96: the merge bot merged before apply had run."""
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)

    code, lines = status(meta, forge, capsys)

    said = [line for line in lines if line.startswith("MANUAL   o snapshot check")]
    assert len(said) == 1
    assert "nothing holds a config pull request until apply has run" in said[0]
    assert "add .github/workflows/snapshot.yml in a config pull request" in said[0]
    assert code == 1


def test_the_snapshot_check_the_bootstrap_writes_is_ok(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)
    pin = tool_pin(local_git)
    forge.files[f"o/meta/{WORKFLOW}"] = workflow_text(pin)

    _, lines = status(meta, forge, capsys)

    assert any(
        line.startswith("OK       o snapshot check: o/meta runs") for line in lines
    )


def test_the_bootstrap_s_clone_not_made_yet_is_told_to_clone_not_to_init(
    tmp_path: Path,
) -> None:
    """The third real run of #96: the clone failed, and status pointed at init org."""
    meta, forge = fresh(tmp_path)
    forge.repos["meta"] = LiveRepo("meta", private=True, description="Org config.")
    forge.files["o/meta/org.yml"] = "org: o\n"
    clone = tmp_path / "meta-clone"

    with pytest.raises(ValueError, match="the bootstrap is done") as error:
        run_status_org(parsed(clone), run=forge, git=local_git)

    said = str(error.value)
    assert "init org" not in said
    assert (
        "GH_TOKEN=$(gh auth token --user principal) git -c credential.helper="
        " -c 'credential.helper=!gh auth git-credential'"
        f" clone https://github.com/o/meta.git {clone}"
        f" && mv {meta}/.secrets {clone}/"
    ) in said
    assert forge.writes() == []


def test_a_clone_directory_the_forge_has_no_config_for_points_at_init_org(
    tmp_path: Path,
) -> None:
    _, forge = fresh(tmp_path)

    with pytest.raises(ValueError, match="init org ORG") as error:
        run_status_org(parsed(tmp_path / "meta-clone"), run=forge, git=local_git)

    assert "the bootstrap is done" not in str(error.value)


def test_a_directory_without_an_org_file_of_no_bootstrap_points_at_init_org(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="init org ORG"):
        run_status_org(parsed(tmp_path / "elsewhere"), run=OrgForge(), git=local_git)


# ORG_SECTION's LABELS_TOKEN declared once more, under another name.
BOARD_TWIN = """\
    - name: PROJECT_BOARD_TOKEN
      scope: all
      purpose: a token with the repo scope, for the labels sync workflow
"""


@pytest.mark.parametrize(
    ("material", "on_forge"),
    [("", False), ("t\n", False), ("t\n", True)],
    ids=["empty-file", "file-only", "on-the-forge"],
)
def test_a_declared_project_board_token_stands_as_any_other_secret(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], material: str, on_forge: bool
) -> None:
    """An org may still declare it; only its name sets its lines apart (#216)."""
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge, ORG_SECTION + BOARD_TWIN)
    for name in ("LABELS_TOKEN", "PROJECT_BOARD_TOKEN"):
        (meta / ".secrets" / name).write_text(material)
        if on_forge:
            forge.org_secrets[name] = "2099-01-01T00:00:00Z"

    _, lines = status(meta, forge, capsys)

    def said(name: str) -> list[str]:
        return [line.replace(name, "<name>") for line in lines if name in line]

    assert said("PROJECT_BOARD_TOKEN")
    assert said("PROJECT_BOARD_TOKEN") == said("LABELS_TOKEN")
