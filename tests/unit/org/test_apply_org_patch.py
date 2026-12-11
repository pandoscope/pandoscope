"""``apply org --patch`` and ``--staged``: apply a chosen part of the plan (#138)."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from pandoscope.org import orgsnapshot, snapshot
from pandoscope.org.forge import run as local_git
from pandoscope.org.orgverbs import run_apply_org

from .metafixture import commit_all, git, open_config_pull
from .orgfake import ORG_SECTION, OrgForge
from .test_apply import stamp_answers
from .test_apply_org import NOW, Bot, checkout, on_main, parsed, ready
from .test_status_org import fresh

Stage = Callable[[Path, list[str]], None]
SNAPSHOTS = [
    "snapshot/org.yml",
    *(f"snapshot/{n}.yml" for n in ("meta", "waybill", "lean")),
]


def settled(
    tmp_path: Path,
    forge: OrgForge,
    *,
    absent: tuple[str, ...] = (),
    section: str = "",
    public: tuple[str, ...] = (),
) -> Path:
    """
    A config pull request of org o whose snapshots match live.

    ``absent`` repositories are not on the forge; ``section`` replaces the
    org section of the org file; ``public`` repositories it declares public.
    """
    meta = checkout(tmp_path, forge)
    for name in public:
        text = (meta / "org.yml").read_text()
        entry = f"  - name: {name}\n"
        (meta / "org.yml").write_text(
            text.replace(entry, f"{entry}    private: false\n")
        )
    if section:
        text = (meta / "org.yml").read_text()
        start = text.index("org_settings:")
        end = text.index("repos:")
        (meta / "org.yml").write_text(text[:start] + section + text[end:])
    for name in absent:
        del forge.repos[name]
    taken = {"by": "apply", "at": "2026-12-08T10:00:00Z", "steps": []}
    orgsnapshot.write(meta, "o", orgsnapshot.take("o", forge), taken)
    for name in ("meta", "waybill", "lean"):
        snapshot.write(meta, name, snapshot.take("o", name, forge), taken)
    commit_all(meta, "chore(snapshot): org o")
    open_config_pull(meta, forge)
    forge.calls.clear()
    return meta


def run(
    meta: Path,
    forge: OrgForge,
    capsys: pytest.CaptureFixture[str],
    stage: Stage | None = None,
    *,
    mode: str = "--patch",
    answers: list[str] | None = None,
) -> tuple[int, list[str], list[str]]:
    """Run apply org in ``mode``; return its exit code, its lines and its prompts."""
    asked: list[str] = []
    replies = list(answers or ["yes"])

    def ask(prompt: str) -> str:
        asked.append(prompt)
        return replies.pop(0) if replies else "yes"

    capsys.readouterr()
    code = run_apply_org(
        parsed(meta, "--workdir", str(meta.parent / "work"), mode),
        run=forge,
        git=local_git,
        stamp_with=stamp_answers,
        ask=ask,
        create_bot=Bot(forge),
        now=lambda: NOW,
        stage=stage or (lambda _meta, _paths: None),
    )
    return code, capsys.readouterr().out.splitlines(), asked


def held(meta: Path, name: str, where: str = "HEAD") -> dict[str, Any]:
    """The snapshot of ``name`` as ``where`` holds it: a commit, or ``""`` the index."""
    text = git(meta, "show", f"{where}:snapshot/{name}.yml")
    data: dict[str, Any] = yaml.safe_load(text)
    return data


def stage_whole(*names: str) -> Stage:
    """Stage the planned snapshots of ``names`` whole, as answering y to each hunk."""

    def stage(meta: Path, paths: list[str]) -> None:
        git(meta, "add", "--", *(f"snapshot/{name}.yml" for name in names))

    return stage


def stage_data(meta: Path, name: str, data: dict[str, Any]) -> None:
    """Stage ``data`` as the snapshot of ``name``, as git add -p stages some hunks."""
    blob = subprocess.run(
        ["git", "hash-object", "-w", "--stdin"],  # noqa: S607 - the test's own git
        cwd=meta,
        input=yaml.safe_dump(data),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    git(
        meta,
        "update-index",
        "--add",
        "--cacheinfo",
        f"100644,{blob},snapshot/{name}.yml",
    )


def test_patch_writes_the_planned_snapshots_and_runs_git_add_p_on_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = settled(tmp_path, forge)
    seen: dict[str, Any] = {}

    def stage(where: Path, paths: list[str]) -> None:
        seen["paths"] = paths
        seen["lean"] = yaml.safe_load((where / "snapshot" / "lean.yml").read_text())

    code, lines, _ = run(meta, forge, capsys, stage)

    assert sorted(seen["paths"]) == sorted(SNAPSHOTS)
    lean = seen["lean"]
    assert lean["settings"]["has_wiki"] is False
    assert lean["variables"]["LABELS_SYNC_ENABLED"] == "true"
    assert "LABELS_TOKEN" in lean["secrets"]
    # Nothing staged: nothing is written, and the run says so.
    assert code == 1
    assert any("nothing is staged" in line for line in lines), lines
    assert forge.writes() == []


def test_patch_applies_exactly_the_staged_snapshot_and_asks_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = settled(tmp_path, forge)

    code, lines, asked = run(meta, forge, capsys, stage_whole("lean"))

    lean, waybill = forge.repos["lean"], forge.repos["waybill"]
    assert lean.settings.get("has_wiki") is False
    assert lean.variables["LABELS_SYNC_ENABLED"] == "true"
    assert "LABELS_TOKEN" in lean.secrets
    assert "has_wiki" not in waybill.settings
    assert waybill.variables == {}
    assert forge.repos["meta"].variables == {}
    # The smaller plan: lean's changes only, approved once.
    plan = lines[lines.index("plan:") + 1 : lines.index("summary:")]
    assert any(line.startswith("CHANGE   o/lean reconcile: settings:") for line in plan)
    assert not any("o/waybill reconcile" in line and "CHANGE" in line for line in plan)
    assert not any("o/meta reconcile" in line and "CHANGE" in line for line in plan)
    assert len(asked) == 1
    assert code in (0, 1), lines


def test_patch_applies_a_staged_part_of_a_snapshot_and_no_more(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = settled(tmp_path, forge)

    def stage(where: Path, paths: list[str]) -> None:
        data = held(where, "lean")
        data["settings"]["has_wiki"] = False
        stage_data(where, "lean", data)

    code, lines, _ = run(meta, forge, capsys, stage)

    lean = forge.repos["lean"]
    assert lean.settings.get("has_wiki") is False, lines
    assert lean.variables == {}
    assert lean.secrets == {}
    assert code in (0, 1), lines


def test_patch_resets_what_was_left_unstaged_and_snapshots_what_was_applied(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = settled(tmp_path, forge)

    _, lines, _ = run(meta, forge, capsys, stage_whole("lean"))

    assert git(meta, "diff", "--cached", "--name-only") == ""
    after = {
        name: yaml.safe_load((meta / "snapshot" / f"{name}.yml").read_text())
        for name in ("lean", "waybill", "meta")
    }
    assert after["lean"]["settings"]["has_wiki"] is False
    assert after["lean"]["variables"]["LABELS_SYNC_ENABLED"] == "true"
    assert after["waybill"]["settings"]["has_wiki"] is True
    assert after["waybill"]["variables"] == {}
    assert after["meta"]["variables"] == {}
    text = "\n".join(lines)
    assert "the snapshot is ready to commit onto config-lean" in text
    message = git(meta, "rev-parse", "--git-path", "pandoscope-snapshot.msg")
    subject = (meta / message).read_text().splitlines()[0]
    assert "a staged part of config" in subject


def test_staged_applies_a_selection_staged_by_other_means(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = settled(tmp_path, forge)

    code, lines, _ = run(meta, forge, capsys, mode="--staged")

    assert code == 1
    assert any("stage the parts to apply" in line for line in lines), lines
    planned = yaml.safe_load((meta / "snapshot" / "waybill.yml").read_text())
    assert planned["settings"]["has_wiki"] is False
    assert forge.writes() == []
    git(meta, "add", "snapshot/waybill.yml")

    code, lines, asked = run(meta, forge, capsys, mode="--staged")

    assert forge.repos["waybill"].settings.get("has_wiki") is False, lines
    assert forge.repos["waybill"].variables["LABELS_SYNC_ENABLED"] == "true"
    assert "has_wiki" not in forge.repos["lean"].settings
    assert forge.repos["lean"].variables == {}
    assert len(asked) == 1
    assert git(meta, "diff", "--cached", "--name-only") == ""


@pytest.mark.parametrize("mode", ["--patch", "--staged"])
def test_the_bootstrap_is_refused_with_a_line_saying_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mode: str
) -> None:
    meta, forge = fresh(tmp_path)
    ready(meta)

    with pytest.raises(ValueError, match="nothing committed to diff against"):
        run(meta, forge, capsys, mode=mode)

    assert forge.writes() == []


def test_finishing_the_bootstrap_is_refused_as_well(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = on_main(tmp_path, forge)

    with pytest.raises(ValueError, match="nothing committed to diff against"):
        run(meta, forge, capsys)

    assert forge.writes() == []


def refused(lines: list[str]) -> str:
    """The refusal's lines, joined."""
    assert "refused:" in lines, lines
    return "\n".join(lines[lines.index("refused:") :])


@pytest.mark.parametrize(
    ("material", "public", "projected"),
    [("t\n", (), True), ("", (), False), ("t\n", ("lean",), False)],
    ids=["filled", "empty", "public"],
)
def test_a_created_repository_s_snapshot_holds_the_secrets_the_run_sets(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    material: str,
    public: tuple[str, ...],
    projected: bool,
) -> None:
    """
    The reconcile sets a private repository's own copy of a secret from its file.

    An empty file sets nothing; a public repository gets no copy of a secret
    scoped all, which its org-level copy reaches.
    """
    forge = OrgForge()
    meta = settled(tmp_path, forge, absent=("lean",), public=public)
    (meta / ".secrets" / "LABELS_TOKEN").write_text(material)
    seen: dict[str, Any] = {}

    def stage(where: Path, paths: list[str]) -> None:
        seen["lean"] = yaml.safe_load((where / "snapshot" / "lean.yml").read_text())
        git(where, "add", "snapshot/lean.yml")

    _, lines, _ = run(meta, forge, capsys, stage)

    secrets = seen["lean"].get("secrets") or {}
    if projected:
        assert secrets == {"LABELS_TOKEN": {"updated_at": "set by this run"}}
    else:
        assert "LABELS_TOKEN" not in secrets
    # The reader takes the secret as planned: the creation staged whole applies.
    assert "refused:" not in lines
    assert ("LABELS_TOKEN" in forge.repos["lean"].secrets) is projected


def test_a_created_repository_needs_its_stamp(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = settled(tmp_path, forge, absent=("lean",))

    def stage(where: Path, paths: list[str]) -> None:
        planned = yaml.safe_load((where / "snapshot" / "lean.yml").read_text())
        assert "first commit stamped" in planned["taken"]["steps"]
        planned["taken"]["steps"].remove("first commit stamped")
        stage_data(where, "lean", planned)

    code, lines, asked = run(meta, forge, capsys, stage)

    assert code == 2, lines
    assert "o/lean: a created repository needs its stamp" in refused(lines)
    assert asked == []
    assert "lean" not in forge.repos
    assert forge.writes() == []


def test_a_repository_s_settings_need_the_repository(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = settled(tmp_path, forge, absent=("lean",))

    def stage(where: Path, paths: list[str]) -> None:
        planned = yaml.safe_load((where / "snapshot" / "lean.yml").read_text())
        assert planned["present"] is True
        planned["present"] = False
        stage_data(where, "lean", planned)

    code, lines, asked = run(meta, forge, capsys, stage)

    assert code == 2, lines
    text = refused(lines)
    assert "o/lean: settings has_wiki needs the repository" in text
    assert asked == []
    assert forge.writes() == []


# An org-level variable scoped except:waybill, and a board org.yml names already.
DOCS_SITE_SECTION = ORG_SECTION.replace(
    "    title: o\n",
    "    title: o\n    url: https://github.com/orgs/o/projects/1\n",
).replace(
    "  secrets:\n",
    "    - name: DOCS_SITE\n      value: https://o.example\n"
    "      scope: except:waybill\n  secrets:\n",
)


def test_a_variable_scoped_to_repositories_needs_those_repositories(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = settled(
        tmp_path, forge, absent=("lean",), section=DOCS_SITE_SECTION, public=("lean",)
    )

    def stage(where: Path, paths: list[str]) -> None:
        planned = yaml.safe_load((where / "snapshot" / "org.yml").read_text())
        assert planned["variables"]["DOCS_SITE"] == "https://o.example"
        git(where, "add", "snapshot/org.yml")

    code, lines, asked = run(meta, forge, capsys, stage)

    assert code == 2, lines
    text = refused(lines)
    assert "o variables DOCS_SITE: scoped except:waybill, it needs o/lean" in text
    assert asked == []
    assert "DOCS_SITE" not in forge.org_variables
    assert forge.writes() == []


def test_an_except_scope_needs_no_private_repository_it_never_reaches(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """
    An ``except:`` copy reaches the public repositories it admits only.

    lean is private, so the org-level DOCS_SITE never reaches it: the variable
    staged without lean's creation hangs together.
    """
    forge = OrgForge()
    meta = settled(tmp_path, forge, absent=("lean",), section=DOCS_SITE_SECTION)

    code, lines, _ = run(meta, forge, capsys, stage_whole("org"))

    assert code != 2, lines
    assert "refused:" not in lines
    assert "lean" not in forge.repos


def test_a_value_staged_in_part_is_refused_before_any_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = settled(tmp_path, forge)

    def stage(where: Path, paths: list[str]) -> None:
        data = held(where, "lean")
        data["settings"]["has_wiki"] = "maybe"
        stage_data(where, "lean", data)

    code, lines, asked = run(meta, forge, capsys, stage)

    assert code == 2, lines
    assert "snapshot/lean.yml settings has_wiki" in refused(lines)
    assert asked == []
    assert forge.writes() == []


def test_a_creation_left_out_leaves_the_smaller_plan_whole(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = settled(tmp_path, forge, absent=("lean",))

    code, lines, _ = run(meta, forge, capsys, stage_whole("waybill"))

    plan = lines[lines.index("plan:") + 1 : lines.index("summary:")]
    assert any(line.startswith("CHANGE   o/waybill reconcile:") for line in plan)
    assert not any("o/lean" in line for line in plan), plan
    assert "lean" not in forge.repos
    assert code in (0, 1), lines


def test_the_terminal_s_stager_runs_git_add_p_on_new_snapshots_too(
    tmp_path: Path,
) -> None:
    """``add_patch`` as apply org runs it, with the owner's answers on stdin."""
    meta = tmp_path / "meta"
    meta.mkdir()
    git(meta, "init", "-q")
    (meta / "snapshot").mkdir()
    (meta / "snapshot" / "old.yml").write_text("a: 1\n")
    git(meta, "add", ".")
    git(meta, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "c")
    (meta / "snapshot" / "old.yml").write_text("a: 2\n")
    (meta / "snapshot" / "new.yml").write_text("b: 1\n")
    script = (
        "import sys; from pathlib import Path;"
        " from pandoscope.org.orgpatch import add_patch;"
        " add_patch(Path(sys.argv[1]), ['snapshot/new.yml', 'snapshot/old.yml'])"
    )

    subprocess.run(  # noqa: S603 - the test's own interpreter
        [sys.executable, "-c", script, str(meta)],
        input="y\nn\n",
        text=True,
        capture_output=True,
        check=True,
    )

    assert git(meta, "show", ":snapshot/new.yml") == "b: 1"
    assert git(meta, "show", ":snapshot/old.yml") == "a: 1"
