from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from pandoscope.cli import build_parser, main
from pandoscope.org.synccredentials import sync_credentials
from pandoscope.org.syncrun import reconcile_repo


def test_a_refusal_prints_its_message_and_exits_two(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "pandoscope.yml"
    path.write_text(
        "owner: someone\nagent: helper-bot\napprovers: [someone]\n"
        "repo:\n  name: lean\n  kind: library\n  purpose: p\n"
    )

    assert main(["status", "repo", str(path)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert "library" in err
    assert "Traceback" not in err


# DECISION:SEC — the reconcilers' --force (rewrite and delete secrets) and
# --seed (lay out placeholders) did not survive the port: no command takes them.
REFUSED_FLAGS = [
    (["status", "repo", "lean", "--force"]),
    (["status", "org", "--meta", "m", "--force"]),
    (["apply", "org", "--meta", "m", "--force"]),
    *(
        [*command, "--seed"]
        for command in (
            ["status", "repo", "lean"],
            ["status", "org", "--meta", "m"],
            ["apply", "repo", "lean"],
            ["apply", "org", "--meta", "m"],
        )
    ),
]


@pytest.mark.parametrize("argv", REFUSED_FLAGS, ids=" ".join)
def test_status_and_apply_take_no_force_or_seed_of_the_reconcilers(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        build_parser().parse_args(argv)
    assert stopped.value.code == 2
    assert f"unrecognized arguments: {argv[-1]}" in capsys.readouterr().err


def test_apply_repos_force_overrides_checks_and_never_reaches_a_reconciler() -> None:
    """Its --force is the principal's override of red checks (``apply``)."""
    assert build_parser().parse_args(["apply", "repo", "lean", "--force"]).force
    for reconciler in (sync_credentials, reconcile_repo):
        assert "force" not in inspect.signature(reconciler).parameters
