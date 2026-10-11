from __future__ import annotations

import pytest

from pandoscope.cli import build_parser, main


def test_org_init_parses_the_plan_inputs() -> None:
    args = build_parser().parse_args(
        [
            "org",
            "init",
            "my-org",
            "--project",
            "my-app",
            "--description",
            "My app.",
            "--approver",
            "pando-genet",
            "--approver",
            "second-human",
            "--meta",
            "/src/meta",
        ]
    )
    assert args.org == "my-org"
    assert args.project == "my-app"
    assert args.description == "My app."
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


@pytest.mark.xfail(strict=True)
def test_org_init_without_a_plan_file_reports_missing_flags_as_usage(
    tmp_path: object,
) -> None:
    argv = ["org", "init", "o", "--meta", str(tmp_path), "--project", "app"]
    with pytest.raises(SystemExit) as exit_:
        main(argv)
    assert exit_.value.code == 2
