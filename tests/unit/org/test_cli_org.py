from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.cli import main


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
