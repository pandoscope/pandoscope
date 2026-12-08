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

    It holds ``shortcodes.json``, an order of another subject,
    and the order branches at steps 1, 2 and 2b of ``PREFIX``.
    """
    bare = tmp_path / "pandoscope" / "waybill.git"
    bare.parent.mkdir()
    git(tmp_path, "init", "--bare", "-b", "main", str(bare))
    seed = tmp_path / "seed"
    git(tmp_path, "clone", str(bare), str(seed))
    (seed / "shortcodes.json").write_text(json.dumps(SHORTCODES))
    (seed / "orders").mkdir()
    (seed / "orders" / ".gitkeep").write_text("")
    git(seed, "add", ".")
    git(seed, "commit", "-m", "seed")
    git(seed, "push", "origin", "main")
    for name in (
        f"{PREFIX}1",
        f"{PREFIX}2",
        f"{PREFIX}2b",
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
    """Run ``place_order`` with ``FIELDS``, or ``fields``, on ``clone``."""
    return place_order(
        FIELDS if fields is None else fields,
        clone,
        dry_run=options.get("dry_run", False),
        session_url=options.get("session_url", SESSION),
        open_pull=pulls,
    )


@pytest.mark.xfail(strict=True, raises=NotImplementedError)
@pytest.mark.parametrize(
    "refused",
    [
        {"model_tier": "Opus"},
        {"subject": "pandoscope/unknown#27"},
        {"tickets": ["not a ticket"]},
        {"checkouts": {"pandoscope/skills": "has space"}},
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


@pytest.mark.xfail(strict=True, raises=NotImplementedError)
def test_the_step_is_one_more_than_the_highest_on_the_remote(
    clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert place(clone, Pulls(), dry_run=True) == 0
    assert f"{PREFIX}3" in capsys.readouterr().out


@pytest.mark.xfail(strict=True, raises=NotImplementedError)
def test_the_first_order_of_a_subject_is_step_1(
    clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fields = {**FIELDS, "subject": "pandoscope/skills#9"}
    assert place(clone, Pulls(), fields, dry_run=True) == 0
    assert "implement_build_opus_sk9_1" in capsys.readouterr().out


@pytest.mark.xfail(strict=True, raises=NotImplementedError)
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


@pytest.mark.xfail(strict=True, raises=NotImplementedError)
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
    assert f"{PREFIX}3" in printed
    assert "subject: pandoscope/pandoscope#27" in printed


@pytest.mark.xfail(strict=True, raises=NotImplementedError)
def test_an_existing_branch_of_the_same_name_is_refused(
    clone: Path, remote: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(clone, "branch", f"order/{PREFIX}3")
    before = state(clone, remote)
    pulls = Pulls()
    assert place(clone, pulls) == 1
    assert state(clone, remote) == before
    assert pulls.opened == []
    assert f"order/{PREFIX}3" in capsys.readouterr().out


@pytest.mark.xfail(strict=True, raises=NotImplementedError)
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


@pytest.mark.xfail(strict=True, raises=NotImplementedError)
def test_placing_pushes_the_order_and_opens_its_pull_request(
    tmp_path: Path, clone: Path, remote: Path
) -> None:
    fields = {**FIELDS, "checkouts": {"pandoscope/skills": "main"}, "base": "next"}
    pulls = Pulls()
    assert place(clone, pulls, fields) == 0
    name = f"{PREFIX}3"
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


@pytest.mark.xfail(strict=True, raises=NotImplementedError)
def test_without_a_session_url_the_order_names_no_session(
    tmp_path: Path, clone: Path, remote: Path
) -> None:
    pulls = Pulls()
    assert place(clone, pulls, session_url=None) == 0
    check = tmp_path / "check"
    git(tmp_path, "clone", "-b", f"order/{PREFIX}3", str(remote), str(check))
    assert "Session" not in git(check, "log", "-1", "--format=%B")
    assert "session" not in pulls.opened[0][4].lower()


@pytest.mark.xfail(strict=True, raises=SystemExit)
def test_order_place_takes_a_flag_for_each_field_of_the_schema_but_id(
    clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flags = {
        "role": ["implementer"],
        "pass": ["build"],
        "model-tier": ["opus"],
        "subject": ["pandoscope/pandoscope#27"],
        "tickets": ["pandoscope/pandoscope#27", "pandoscope/skills#195"],
        "checkouts": ["pandoscope/skills=main", "pandoscope/meta=next"],
        "base": ["next"],
        "result": ["not used"],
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
    assert order["id"] == f"{PREFIX}3"


@pytest.mark.xfail(strict=True, raises=SystemExit)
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


@pytest.mark.parametrize("flag", ["--id", "--name", "--step"])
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
    ]
    with pytest.raises(SystemExit) as exit_:
        main([*argv, flag, "x"])
    assert exit_.value.code == 2


@pytest.mark.xfail(strict=True, raises=NotImplementedError)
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
