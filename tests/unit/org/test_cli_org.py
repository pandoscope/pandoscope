from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.cli import build_parser, main


def test_org_init_parses_the_plan_inputs() -> None:
    args = build_parser().parse_args(
        [
            "org",
            "init",
            "somnus-app",
            "--project",
            "somnus",
            "--description",
            "Battery wake diagnosis.",
            "--approver",
            "pando-genet",
            "--approver",
            "second-human",
            "--meta",
            "/src/meta",
        ]
    )
    assert args.org == "somnus-app"
    assert args.project == "somnus"
    assert args.description == "Battery wake diagnosis."
    assert args.approver == ["pando-genet", "second-human"]
    assert args.meta == "/src/meta"
    assert args.workdir is None


@pytest.mark.parametrize("missing", ["--meta"])
def test_org_init_requires_every_plan_input(missing: str) -> None:
    given = {
        "--project": "p",
        "--description": "d",
        "--approver": "a",
        "--meta": "m",
    }
    argv = ["org", "init", "o"]
    for flag, value in given.items():
        if flag != missing:
            argv += [flag, value]
    with pytest.raises(SystemExit):
        build_parser().parse_args(argv)


def test_org_init_without_a_plan_file_reports_missing_flags_as_usage(
    tmp_path: object,
) -> None:
    argv = ["org", "init", "o", "--meta", str(tmp_path), "--project", "app"]
    with pytest.raises(SystemExit) as exit_:
        main(argv)
    assert exit_.value.code == 2


@pytest.mark.xfail(strict=True, reason="finding 10: a refusal is a traceback")
def test_a_refusal_prints_its_message_and_exits_two(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "pandoscope.yml"
    path.write_text(
        "owner: someone\nagent: helper-bot\napprovers: [someone]\n"
        "repo:\n  name: lean\n  kind: library\n  purpose: p\n"
    )

    assert main(["repo", "sync", str(path), "--dry-run"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert "library" in err
    assert "Traceback" not in err
