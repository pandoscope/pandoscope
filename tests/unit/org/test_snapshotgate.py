"""``status snapshot``: a config pull request carries its snapshots (#88)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.org import snapshot
from pandoscope.org.forge import run as local_git
from pandoscope.org.snapshotgate import GateReport, snapshot_gate

from .metafixture import commit_all, git, make_meta

APP_ENTRY = """\
  - name: app
    kind: code
    purpose: The app.
"""
FINISHED = ["exists created", "first commit stamped", "reconcile OK", "check OK"]


def on_branch(meta: Path) -> None:
    """Put ``meta`` on the config pull request's branch."""
    git(meta, "switch", "-q", "-c", "config-app")


def add_entry(meta: Path, entry: str = APP_ENTRY) -> str:
    """Add ``entry`` to the org file and commit it; return the config commit."""
    org_file = meta / "org.yml"
    org_file.write_text(org_file.read_text() + entry)
    return commit_all(meta, "feat: add an entry")


def take(
    meta: Path,
    name: str,
    config: str,
    *,
    by: str = "apply",
    steps: list[str] | None = None,
) -> str:
    """Commit the snapshot an ``apply`` of ``config`` wrote; return its commit."""
    taken = {
        "by": by,
        "config": config,
        "at": "2026-12-04T10:00:00Z",
        "login": "principal",
        "steps": FINISHED if steps is None else steps,
    }
    snapshot.write(meta, name, {"present": True}, taken)
    return commit_all(meta, f"chore(snapshot): {name}")


def gate(meta: Path, base: str = "origin/main") -> GateReport:
    return snapshot_gate(meta, base, git=local_git)


@pytest.mark.xfail(strict=True)
def test_an_added_entry_with_the_snapshot_of_its_config_passes(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    config = add_entry(meta)
    take(meta, "app", config)

    report = gate(meta)

    assert report.code == 0
    assert [(record.what, record.state) for record in report.records] == [
        ("o/app", "OK")
    ]
