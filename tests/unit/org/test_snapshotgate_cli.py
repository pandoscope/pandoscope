"""``pandoscope status snapshot`` on the command line (#88)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.cli import main
from pandoscope.org.snapshotgate import default_base

from .metafixture import ORG_YML, make_meta
from .orgfake import ORG_SECTION
from .test_snapshotgate import add_entry, on_branch


def test_the_base_defaults_to_the_branch_a_github_pull_request_merges_into() -> None:
    assert default_base({"GITHUB_BASE_REF": "main"}) == "origin/main"
    # GitHub Actions sets the variable empty outside a pull_request run.
    assert default_base({"GITHUB_BASE_REF": ""}) == "origin/HEAD"
    assert default_base({}) == "origin/HEAD"


def test_it_prints_its_first_line_then_a_line_per_record(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GITHUB_BASE_REF", raising=False)
    # The org section first: the entry added goes to the end of the repositories.
    meta = make_meta(tmp_path, ORG_SECTION + ORG_YML)
    on_branch(meta)
    add_entry(meta)

    code = main(["status", "snapshot", "--meta", str(meta)])

    lines = capsys.readouterr().out.splitlines()
    assert code == 1
    assert lines[0].startswith(f"{meta}: pull request ")
    assert ", merging into origin/HEAD; newest config commit " in lines[0]
    assert lines[1].startswith(
        "MISSING  o/app: snapshot/app.yml is not part of the pull request"
    )
    assert lines[2].startswith(
        "MISSING  o org: snapshot/org.yml is not part of the pull request"
    )
    assert len(lines) == 3


def test_refused_input_exits_2_naming_why(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta = make_meta(tmp_path)

    code = main(["status", "snapshot", "--meta", str(meta), "--base", "nowhere"])

    assert code == 2
    assert "does not know nowhere" in capsys.readouterr().err
