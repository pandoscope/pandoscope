from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pandoscope.cli import main

START: dict[str, Any] = {
    "order_id": "implement_build_opus_pando120_2",
    "role": "implementer",
    "session_id": "session_01Rat4teS4Q263fYtWVL1Pix",
    "checkouts": [
        {
            "repository": "pandoscope/waybill",
            "commit": "0ffe517e73008929cea4d1588530295dc446e6fa",
        }
    ],
    "state": "incomplete",
}


def results(tmp_path: Path) -> Path:
    """The results folder of a waybill checkout."""
    folder = tmp_path / "results"
    folder.mkdir()
    return folder


def write(folder: Path, name: str, data: Any) -> Path:
    """Write ``data`` as the result file ``<folder>/<name>.json``."""
    path = folder / f"{name}.json"
    path.write_text(json.dumps(data))
    return path


@pytest.mark.xfail(strict=True)
def test_result_check_passes_a_valid_start_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write(results(tmp_path), START["order_id"], START)
    assert main(["result", "check", str(path)]) == 0
    assert capsys.readouterr().out == f"{path}: ok\n"


@pytest.mark.xfail(strict=True)
def test_result_check_names_each_failing_file_and_its_fields(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = results(tmp_path)
    good = write(folder, "good", START)
    no_id = write(
        folder, "no_id", {k: v for k, v in START.items() if k != "session_id"}
    )
    bad_state = write(folder, "bad_state", {**START, "state": "done"})
    code = main(["result", "check", str(no_id), str(good), str(bad_state)])
    out = capsys.readouterr().out.splitlines()
    assert code == 1
    assert f"{good}: ok" in out
    assert [line for line in out if line.startswith(f"{no_id}: ")] == [
        f"{no_id}: session_id: 'session_id' is a required property"
    ]
    failing_state = [line for line in out if line.startswith(f"{bad_state}: ")]
    assert len(failing_state) == 1
    assert failing_state[0].startswith(f"{bad_state}: state: ")


@pytest.mark.xfail(strict=True)
def test_result_check_exits_non_zero_when_the_last_file_alone_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = results(tmp_path)
    good = write(folder, "good", START)
    bad = write(folder, "bad", {**START, "role": "orchestrator"})
    assert main(["result", "check", str(good), str(bad)]) == 1
    assert f"{bad}: role: " in capsys.readouterr().out


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize(
    ("content", "reason"),
    [("{not json", "Expecting property name"), (None, "No such file")],
)
def test_result_check_names_a_file_it_cannot_read(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    content: str | None,
    reason: str,
) -> None:
    path = results(tmp_path) / "broken.json"
    if content is not None:
        path.write_text(content)
    assert main(["result", "check", str(path)]) == 1
    out = capsys.readouterr().out
    assert out.startswith(f"{path}: cannot check: ")
    assert reason in out


@pytest.mark.xfail(strict=True)
def test_result_check_fails_a_file_that_holds_no_object(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write(results(tmp_path), "list", [START])
    assert main(["result", "check", str(path)]) == 1
    assert capsys.readouterr().out == (
        f"{path}: result: the result is not a JSON object\n"
    )
