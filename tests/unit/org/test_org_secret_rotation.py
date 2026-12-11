"""
``status org`` and ``apply org`` replace a secret whose file is newer than its copy.

At org level ``orgsecrets`` reports the planned replacement and
``orgwrites`` makes it; on each repository the credentials reconciler does
(``test_sync_credentials_rotation``).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import pytest

from pandoscope.org.orgsection import Board, OrgSection, ReleaseBot, Secret
from pandoscope.org.orgwrites import REPLACED, read_back, write_org_level
from pandoscope.org.records import Record

from .metafixture import open_config_pull
from .orgfake import OrgForge
from .synchelp import AFTER, AT, BEFORE, UPDATED, material
from .test_apply_org import apply, checkout
from .test_status_org import config_checkout, status

NEWER = "the file is newer than the forge's secret"
# A forge's copy updated after the file changed (AFTER): never replaced.
LATER = "2026-12-03T00:00:00Z"


@pytest.mark.xfail(strict=True, reason="red: #137 finding 5")
def test_status_org_plans_replacing_the_org_secret_and_each_copy_from_a_newer_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)
    forge.org_secrets["LABELS_TOKEN"] = UPDATED
    forge.repos["lean"].secrets["LABELS_TOKEN"] = UPDATED
    material(meta / ".secrets" / "LABELS_TOKEN", AFTER, "t\n")
    path = ".secrets/LABELS_TOKEN"

    code, lines = status(meta, forge, capsys)

    assert code == 1
    assert (
        f"CHANGE   o secrets LABELS_TOKEN: {NEWER}: would replace it from {path}"
        in lines
    )
    assert (
        f"CHANGE   o/lean reconcile: credentials: DRIFT   lean secret LABELS_TOKEN:"
        f" {NEWER}: would replace it from {path} (would fix)"
    ) in lines
    assert forge.writes() == []


@pytest.mark.parametrize("changed", [BEFORE, AT], ids=["older", "equal"])
def test_status_org_leaves_a_secret_whose_file_is_not_newer_as_a_note(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], changed: datetime
) -> None:
    forge = OrgForge()
    meta = config_checkout(tmp_path, forge)
    forge.org_secrets["LABELS_TOKEN"] = UPDATED
    forge.repos["lean"].secrets["LABELS_TOKEN"] = UPDATED
    material(meta / ".secrets" / "LABELS_TOKEN", changed, "t\n")

    _, lines = status(meta, forge, capsys)

    assert f"NOTE     o secrets LABELS_TOKEN: exists, updated {UPDATED}" in "\n".join(
        lines
    )
    assert not any(NEWER in line for line in lines)


@pytest.mark.xfail(strict=True, reason="red: #137 finding 5")
def test_apply_org_replaces_the_org_secret_once_after_the_approval(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = OrgForge()
    meta = checkout(tmp_path, forge)
    for name in ("meta", "waybill", "lean"):
        forge.repos[name].secrets["LABELS_TOKEN"] = LATER
    material(meta / ".secrets" / "LABELS_TOKEN", AFTER, "material t\n")
    path = ".secrets/LABELS_TOKEN"
    open_config_pull(meta, forge)

    code, lines = apply(meta, forge, capsys, answer=None)

    assert code == 1
    assert (
        f"CHANGE   o secrets LABELS_TOKEN: {NEWER}: would replace it from {path}"
        in lines
    )
    assert forge.writes() == []

    _, lines = apply(meta, forge, capsys)

    sets = [cmd for cmd in forge.writes() if cmd[:2] == ("bash", "-c")]
    assert [cmd[4:6] for cmd in sets] == [("LABELS_TOKEN", "o")]
    assert '< "$3"' in sets[0][2]
    assert f"DONE     o secrets LABELS_TOKEN: {NEWER}: replaced it from {path}" in lines
    assert forge.org_secrets["LABELS_TOKEN"] != UPDATED
    assert not any("material t" in arg for cmd in forge.calls for arg in cmd)
    assert "material t" not in "\n".join(lines)


def test_a_replaced_secret_whose_update_time_did_not_move_is_drift_not_done() -> None:
    section = OrgSection(
        "free",
        "merge-bot",
        Board("o"),
        ReleaseBot("o-release-bot"),
        secrets=[Secret("LABELS_TOKEN")],
    )
    written = [
        Record(
            "o secrets LABELS_TOKEN",
            "DONE",
            f"{NEWER}: replaced it from x",
            REPLACED,
            UPDATED,
        )
    ]
    same = {"secrets": {"LABELS_TOKEN": {"updated_at": UPDATED}}}
    moved = {"secrets": {"LABELS_TOKEN": {"updated_at": LATER}}}

    [kept] = read_back("o", section, written, same)
    [taken] = read_back("o", section, written, moved)

    assert kept.state == "DRIFT"
    assert f"still updated {UPDATED} after the run: not taken" in kept.text
    assert taken.state == "DONE"


def test_a_section_the_forge_did_not_show_is_never_written_over(tmp_path: Path) -> None:
    """A name missing from a listing the forge refused is unknown, not absent."""
    secrets = tmp_path / ".secrets"
    secrets.mkdir()
    material(secrets / "LABELS_TOKEN", AFTER)
    section = OrgSection(
        "free",
        "merge-bot",
        Board("o"),
        ReleaseBot("o-release-bot"),
        secrets=[Secret("LABELS_TOKEN")],
    )
    refused = {"unreadable": "HTTP 403"}
    calls: list[list[str]] = []

    def run(cmd: Sequence[str], cwd: Path | None = None) -> str:
        calls.append(list(cmd))
        return ""

    live = {"variables": refused, "secrets": refused}
    records = write_org_level("o", section, [], live, tmp_path, run)

    assert calls == []
    assert [(record.what, record.state) for record in records] == [
        ("o variables", "UNREAD"),
        ("o secrets", "UNREAD"),
    ]
