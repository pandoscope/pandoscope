"""``pandoscope order place`` against a waybill clone and its remote (#27)."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest
import yaml

from pandoscope.cli import main
from pandoscope.reinset.order import ROLES, SCHEMA_PATH
from pandoscope.reinset.place import open_pull_request, place_order

SHORTCODES = {"repos": {"pando": "pandoscope/pandoscope", "sk": "pandoscope/skills"}}
FIELDS: dict[str, Any] = {
    "role": "implementer",
    "pass": "build",
    "model_tier": "opus",
    "subject": "pandoscope/pandoscope#27",
    "tickets": ["pandoscope/pandoscope#27", "pandoscope/skills#195"],
}
PREFIX = "implement_build_opus_pando27_"
SESSION = "https://claude.ai/code/session_placer"


# A review of the subject, whose findings a fix order answers.
REVIEW = "review_spec-fidelity_opus_pando27_1"
FINDING = {"file": "src/x.py", "line": 3, "finding": "the name is off"}
FIX = {**FIELDS, "pass": "fix"}


def git(cwd: Path, *args: str) -> str:
    """Run git in ``cwd`` and return its output."""
    done = subprocess.run(  # noqa: S603 - a test's own git commands
        ["git", *args],  # noqa: S607
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout


class Pulls:
    """Records each pull request that ``place_order`` opens."""

    def __init__(self) -> None:
        self.opened: list[tuple[str, str, str, str, str]] = []

    def __call__(self, repo: str, head: str, base: str, title: str, body: str) -> str:
        self.opened.append((repo, head, base, title, body))
        return f"https://github.com/{repo}/pull/1"


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    """
    The waybill's remote, ``pandoscope/waybill.git``, on its default branch ``main``.

    It holds ``shortcodes.json``, ``dispositions/`` without an entry,
    an order of another subject,
    an order of another tier at step 1,
    and the order branches at steps 2, 2b and 5 of ``PREFIX``.
    """
    bare = tmp_path / "pandoscope" / "waybill.git"
    bare.parent.mkdir()
    git(tmp_path, "init", "--bare", "-b", "main", str(bare))
    seed = tmp_path / "seed"
    git(tmp_path, "clone", str(bare), str(seed))
    (seed / "shortcodes.json").write_text(json.dumps(SHORTCODES))
    (seed / "orders").mkdir()
    (seed / "orders" / ".gitkeep").write_text("")
    (seed / "dispositions").mkdir()
    (seed / "dispositions" / "README.md").write_text("# Disposition files\n")
    git(seed, "add", ".")
    git(seed, "commit", "-m", "seed")
    git(seed, "push", "origin", "main")
    for name in (
        f"{PREFIX}2",
        f"{PREFIX}2b",
        f"{PREFIX}5",
        "implement_build_sonnet_pando27_1",
        "implement_build_opus_pando28_7",
    ):
        git(seed, "push", "origin", f"main:refs/heads/order/{name}")
    return bare


@pytest.fixture
def clone(tmp_path: Path, remote: Path) -> Path:
    """A clone of the waybill, on ``main``."""
    path = tmp_path / "waybill"
    git(tmp_path, "clone", str(remote), str(path))
    return path


def review_result(
    clone: Path, remote: Path, review: str, findings: list[dict[str, Any]]
) -> None:
    """
    Push the branch ``order/<review>`` with ``results/<review>.json`` to ``remote``.

    The result holds ``findings``. The clone has not fetched the branch.
    """
    seed = clone.parent / "review-seed"
    git(clone.parent, "clone", "-q", str(remote), str(seed))
    git(seed, "switch", "-q", "-c", f"order/{review}")
    (seed / "results").mkdir()
    result = {"order_id": review, "role": "reviewer", "findings": findings}
    (seed / "results" / f"{review}.json").write_text(json.dumps(result))
    git(seed, "add", "-A")
    git(seed, "commit", "-q", "-m", f"result: {review}")
    git(seed, "push", "-q", "origin", f"order/{review}")


def dispositions(clone: Path, owner: str) -> None:
    """Commit ``dispositions/review-x.yml`` with one open entry that ``owner`` owns."""
    folder = clone / "dispositions"
    entry = {"finding": 0, "at": "src/x.py:3", "owner": [owner], "status": "open"}
    (folder / "review-x.yml").write_text(
        yaml.safe_dump({"order": "review-x", "entries": [entry]})
    )
    git(clone, "add", "-A")
    git(clone, "commit", "-q", "-m", "dispositions")


def heads(repo: Path) -> str:
    """The branches of ``repo`` and their commits."""
    return git(repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads")


def state(clone: Path, remote: Path) -> tuple[str, str, str, str]:
    """What placing changes: both repos' branches, the clone's HEAD and its files."""
    return (
        heads(remote),
        heads(clone),
        git(clone, "rev-parse", "HEAD"),
        git(clone, "status", "--porcelain", "--ignored"),
    )


def place(
    clone: Path, pulls: Pulls, fields: dict[str, Any] | None = None, **options: Any
) -> int:
    """Run ``place_order`` with ``FIELDS``, or ``fields``, on ``clone``, at step 1."""
    return place_order(
        FIELDS if fields is None else fields,
        clone,
        step=options.get("step", 1),
        dry_run=options.get("dry_run", False),
        session_url=options.get("session_url", SESSION),
        open_pull=pulls,
    )


@pytest.mark.parametrize(
    "refused",
    [
        {"model_tier": "Opus"},
        {"subject": "pandoscope/unknown#27"},
        {"tickets": ["not a ticket"]},
        {"checkouts": {"pandoscope/skills": "has space"}},
        # A slash in a field puts a slash in the computed name.
        {"subject": "pandoscope/pandoscope"},
        {"pass": "build/fix"},
        {"model_tier": "op/us"},
    ],
)
def test_fields_the_check_refuses_place_nothing(
    clone: Path,
    remote: Path,
    refused: dict[str, Any],
    capsys: pytest.CaptureFixture[str],
) -> None:
    before = state(clone, remote)
    pulls = Pulls()
    assert place(clone, pulls, {**FIELDS, **refused}) == 1
    assert state(clone, remote) == before
    assert pulls.opened == []
    assert next(iter(refused)) in capsys.readouterr().out


def placed_name(argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    """The name that a dry run of ``order place`` with ``argv`` prints."""
    assert main(["order", "place", *argv, "--dry-run"]) == 0
    printed = capsys.readouterr().out
    return str(yaml.safe_load(printed[printed.index("id: ") :])["id"])


def flags(clone: Path) -> list[str]:
    """The flags of ``FIELDS``, on ``clone``."""
    return [
        "--waybill",
        str(clone),
        "--role",
        "implementer",
        "--pass",
        "build",
        "--model-tier",
        "opus",
        "--subject",
        "pandoscope/pandoscope#27",
        "--tickets",
        "pandoscope/pandoscope#27",
    ]


def test_without_step_the_name_ends_in_step_1(
    clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert placed_name(flags(clone), capsys) == f"{PREFIX}1"


@pytest.mark.parametrize("step", ["3", "1", "7"])
def test_the_name_ends_in_the_step_given_whatever_other_steps_exist(
    clone: Path, step: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert placed_name([*flags(clone), "--step", step], capsys) == f"{PREFIX}{step}"


def test_an_existing_branch_at_the_step_gives_the_letter_b(
    clone: Path, remote: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(remote, "branch", "-D", f"order/{PREFIX}2b")
    assert placed_name([*flags(clone), "--step", "2"], capsys) == f"{PREFIX}2b"
    assert placed_name([*flags(clone), "--step", "5"], capsys) == f"{PREFIX}5b"


def test_existing_branches_at_2_and_2b_give_the_letter_c(
    clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert placed_name([*flags(clone), "--step", "2"], capsys) == f"{PREFIX}2c"


def test_the_letter_follows_the_highest_letter_at_the_step(
    clone: Path, remote: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(remote, "branch", "-D", f"order/{PREFIX}2")
    assert placed_name([*flags(clone), "--step", "2"], capsys) == f"{PREFIX}2c"


def test_a_step_whose_letters_are_all_taken_is_refused(
    clone: Path, remote: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(remote, "branch", f"order/{PREFIX}2z", "main")
    before = state(clone, remote)
    pulls = Pulls()
    assert place(clone, pulls, step=2) == 1
    assert state(clone, remote) == before
    assert pulls.opened == []
    assert "--step" in capsys.readouterr().out


@pytest.mark.parametrize("step", ["0", "-1", "2b", "b", "x", "1.5", "", "²"])
def test_step_refuses_anything_but_a_positive_whole_number(
    clone: Path, step: str
) -> None:
    with pytest.raises(SystemExit) as exit_:
        main(["order", "place", *flags(clone), "--dry-run", "--step", step])
    assert exit_.value.code == 2


@pytest.mark.parametrize("step", [0, -1])
def test_place_order_refuses_a_step_below_1(clone: Path, step: int) -> None:
    with pytest.raises(ValueError, match="step"):
        place(clone, Pulls(), step=step, dry_run=True)


def test_the_first_order_of_a_subject_is_step_1(
    clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fields = {**FIELDS, "subject": "pandoscope/skills#9"}
    assert place(clone, Pulls(), fields, dry_run=True) == 0
    assert "implement_build_opus_sk9_1" in capsys.readouterr().out


@pytest.mark.parametrize("role", ROLES)
def test_the_computed_name_passes_the_order_check_for_every_role(
    clone: Path, role: str, capsys: pytest.CaptureFixture[str]
) -> None:
    fields = {**FIELDS, "role": role, "pass": "spec-fidelity"}
    assert place(clone, Pulls(), fields, dry_run=True) == 0
    printed = capsys.readouterr().out
    order = yaml.safe_load(printed[printed.index("id: ") :])
    path = clone / "orders" / f"{order['id']}.yml"
    path.write_text(yaml.safe_dump(order))
    assert main(["order", "check", str(path)]) == 0, capsys.readouterr().out


def test_a_fix_order_that_answers_a_review_with_findings_is_placed(
    clone: Path, remote: Path
) -> None:
    review_result(clone, remote, REVIEW, [FINDING])
    pulls = Pulls()
    assert place(clone, pulls, {**FIX, "answers": REVIEW}) == 0
    branch = "order/implement_fix_opus_pando27_1"
    placed = yaml.safe_load(
        git(remote, "show", f"{branch}:orders/implement_fix_opus_pando27_1.yml")
    )
    assert placed["answers"] == REVIEW
    assert [opened[1] for opened in pulls.opened] == [branch]


def test_a_fix_order_with_an_open_entry_of_its_subject_is_placed(
    clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dispositions(clone, "pandoscope/pandoscope#27")
    assert place(clone, Pulls(), FIX, dry_run=True) == 0
    assert "implement_fix_opus_pando27_1" in capsys.readouterr().out


@pytest.mark.parametrize("findings", [None, []])
def test_a_fix_order_without_work_places_nothing(
    clone: Path,
    remote: Path,
    findings: list[dict[str, Any]] | None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # An open entry of another subject gives this fix no work.
    dispositions(clone, "pandoscope/pandoscope#28")
    fields: dict[str, Any] = dict(FIX)
    if findings is not None:
        review_result(clone, remote, REVIEW, findings)
        fields["answers"] = REVIEW
    before = state(clone, remote)
    pulls = Pulls()
    assert place(clone, pulls, fields) == 1
    assert state(clone, remote) == before
    assert pulls.opened == []
    assert "work list: the fix order has no work" in capsys.readouterr().out


def test_a_dry_run_writes_nothing_outside_the_scratch_place(
    tmp_path: Path,
    clone: Path,
    remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))

    def files() -> dict[str, bytes]:
        return {
            str(path): path.read_bytes()
            for path in sorted(tmp_path.rglob("*"))
            if path.is_file() and scratch not in path.parents
        }

    before = files()
    pulls = Pulls()
    assert place(clone, pulls, dry_run=True) == 0
    assert files() == before
    assert pulls.opened == []
    printed = capsys.readouterr().out
    assert f"{PREFIX}1" in printed
    assert "subject: pandoscope/pandoscope#27" in printed


def test_an_existing_branch_of_the_same_name_is_refused(
    clone: Path, remote: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(clone, "branch", f"order/{PREFIX}1")
    before = state(clone, remote)
    pulls = Pulls()
    assert place(clone, pulls) == 1
    assert state(clone, remote) == before
    assert pulls.opened == []
    assert f"order/{PREFIX}1" in capsys.readouterr().out


def test_a_clone_with_uncommitted_changes_is_refused(
    clone: Path, remote: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (clone / "notes.txt").write_text("uncommitted")
    before = state(clone, remote)
    pulls = Pulls()
    assert place(clone, pulls) == 1
    assert state(clone, remote) == before
    assert pulls.opened == []
    assert "uncommitted" in capsys.readouterr().out


def test_placing_pushes_the_order_and_opens_its_pull_request(
    tmp_path: Path, clone: Path, remote: Path
) -> None:
    fields = {**FIELDS, "checkouts": {"pandoscope/skills": "main"}, "base": "next"}
    pulls = Pulls()
    assert place(clone, pulls, fields) == 0
    name = f"{PREFIX}1"
    branch = f"order/{name}"
    check = tmp_path / "check"
    git(tmp_path, "clone", "-b", branch, str(remote), str(check))
    assert yaml.safe_load((check / "orders" / f"{name}.yml").read_text()) == {
        "id": name,
        **fields,
    }
    assert git(check, "rev-parse", "HEAD~1") == git(check, "rev-parse", "origin/main")
    message = git(check, "log", "-1", "--format=%B")
    for text in (name, *FIELDS["tickets"], FIELDS["subject"], SESSION):
        assert text in message
    [(repo, head, base, title, body)] = pulls.opened
    assert (repo, head, base, title) == (
        "pandoscope/waybill",
        branch,
        "main",
        f"order: {name}",
    )
    for text in (*FIELDS["tickets"], FIELDS["subject"], SESSION):
        assert text in body


def test_without_a_session_url_the_order_names_no_session(
    tmp_path: Path, clone: Path, remote: Path
) -> None:
    pulls = Pulls()
    assert place(clone, pulls, session_url=None) == 0
    check = tmp_path / "check"
    git(tmp_path, "clone", "-b", f"order/{PREFIX}1", str(remote), str(check))
    assert "Session" not in git(check, "log", "-1", "--format=%B")
    assert "session" not in pulls.opened[0][4].lower()


def test_order_place_takes_a_flag_for_each_field_of_the_schema_but_id(
    clone: Path, remote: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Only a fix order names the review it answers in `answers`,
    # and the review's result on its branch holds the fix's work.
    review_result(clone, remote, REVIEW, [FINDING])
    flags = {
        "role": ["implementer"],
        "pass": ["fix"],
        "model-tier": ["opus"],
        "subject": ["pandoscope/pandoscope#27"],
        "tickets": ["pandoscope/pandoscope#27", "pandoscope/skills#195"],
        "checkouts": ["pandoscope/skills=main", "pandoscope/meta=next"],
        "base": ["next"],
        "result": ["not used"],
        "answers": [REVIEW],
    }
    schema = json.loads(SCHEMA_PATH.read_text())
    assert {flag.replace("-", "_") for flag in flags} == set(schema["properties"]) - {
        "id"
    }
    argv = ["order", "place", "--waybill", str(clone), "--dry-run"]
    for flag, values in flags.items():
        argv += [f"--{flag}", *values]
    assert main(argv) == 0
    printed = capsys.readouterr().out
    order = yaml.safe_load(printed[printed.index("id: ") :])
    assert order["checkouts"] == {
        "pandoscope/skills": "main",
        "pandoscope/meta": "next",
    }
    assert order["tickets"] == ["pandoscope/pandoscope#27", "pandoscope/skills#195"]
    assert order["answers"] == REVIEW
    assert order["id"] == "implement_fix_opus_pando27_1"


def test_order_place_reads_the_session_url_from_the_environment(
    clone: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    opened: list[str] = []

    def fake_pull(repo: str, head: str, base: str, title: str, body: str) -> str:
        opened.append(body)
        return "https://github.com/pandoscope/waybill/pull/1"

    monkeypatch.setenv("LEDGER_SESSION_URL", SESSION)
    monkeypatch.setattr("pandoscope.cli.open_pull_request", fake_pull, raising=False)
    argv = ["order", "place", "--waybill", str(clone), "--role", "implementer"]
    argv += ["--pass", "build", "--model-tier", "opus"]
    argv += [
        "--subject",
        "pandoscope/pandoscope#27",
        "--tickets",
        "pandoscope/pandoscope#27",
    ]
    assert main(argv) == 0
    assert SESSION in opened[0]
    assert "https://github.com/pandoscope/waybill/pull/1" in capsys.readouterr().out


def test_order_place_without_tickets_is_refused(
    clone: Path, remote: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pulls = Pulls()
    monkeypatch.setattr("pandoscope.cli.open_pull_request", pulls, raising=False)
    argv = flags(clone)
    without_tickets = argv[: argv.index("--tickets")]
    before = state(clone, remote)
    with pytest.raises(SystemExit) as exit_:
        main(["order", "place", *without_tickets])
    assert exit_.value.code == 2
    assert state(clone, remote) == before
    assert pulls.opened == []


@pytest.mark.parametrize("flag", ["--id", "--name"])
def test_order_place_refuses_a_flag_the_schema_does_not_know(
    clone: Path, flag: str
) -> None:
    argv = ["order", "place", "--waybill", str(clone), "--role", "implementer"]
    argv += [
        "--pass",
        "build",
        "--model-tier",
        "opus",
        "--subject",
        "pandoscope/pandoscope#27",
        "--tickets",
        "pandoscope/pandoscope#27",
    ]
    with pytest.raises(SystemExit) as exit_:
        main([*argv, flag, "x"])
    assert exit_.value.code == 2


def test_open_pull_request_posts_the_pull_request_with_gh_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = tmp_path / "calls"
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(
        "#!/bin/sh\n"
        f'printf "%s\\n" "$@" > {calls}\n'
        'echo \'{"html_url": "https://github.com/pandoscope/waybill/pull/9"}\'\n'
    )
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{gh.parent}{os.pathsep}{os.environ['PATH']}")
    url = open_pull_request(
        "pandoscope/waybill", "order/x_1", "main", "order: x_1", "body"
    )
    assert url == "https://github.com/pandoscope/waybill/pull/9"
    args = calls.read_text().splitlines()
    assert args[:4] == ["api", "-X", "POST", "repos/pandoscope/waybill/pulls"]
    for field in ("title=order: x_1", "head=order/x_1", "base=main", "body=body"):
        assert field in args
