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


def test_an_added_entry_without_its_snapshot_fails_naming_it(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    add_entry(meta)

    report = gate(meta)

    assert report.code == 1
    [record] = report.records
    assert (record.what, record.state) == ("o/app", "MISSING")
    assert "snapshot/app.yml is not part of the pull request" in record.text
    assert "pandoscope apply repo app" in record.text


def test_a_snapshot_the_base_already_holds_is_not_part_of_the_pull_request(
    tmp_path: Path,
) -> None:
    meta = make_meta(tmp_path)
    take(meta, "lean", git(meta, "rev-parse", "HEAD"))
    git(meta, "push", "-q", "origin", "main")
    on_branch(meta)
    org_file = meta / "org.yml"
    org_file.write_text(org_file.read_text().replace("A trial project.", "Lean."))
    commit_all(meta, "feat: reword lean's purpose")

    report = gate(meta)

    assert report.code == 1
    [record] = report.records
    assert (record.what, record.state) == ("o/lean", "MISSING")
    assert "snapshot/lean.yml is not part of the pull request" in record.text


def test_the_snapshot_of_a_refusal_on_drift_fails(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    config = add_entry(meta)
    take(meta, "app", config, by="refusal", steps=[])

    report = gate(meta)

    assert report.code == 1
    [record] = report.records
    assert (record.what, record.state) == ("o/app", "MISSING")
    assert "is from a refusal, not from a finished apply" in record.text
    assert "run `pandoscope apply repo app --meta <checkout>` again" in record.text


def test_the_snapshot_of_a_run_with_a_failed_step_fails(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    config = add_entry(meta)
    take(meta, "app", config, steps=["exists created", "first commit FAILED"])

    report = gate(meta)

    assert report.code == 1
    [record] = report.records
    assert (record.what, record.state) == ("o/app", "MISSING")
    assert "step first commit failed, not from a finished apply" in record.text


def test_a_snapshot_older_than_the_newest_config_commit_fails(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    first = add_entry(meta)
    take(meta, "app", first)
    org_file = meta / "org.yml"
    org_file.write_text(org_file.read_text().replace("The app.", "The new app."))
    newest = commit_all(meta, "feat: reword app's purpose")

    report = gate(meta)

    assert report.code == 1
    [record] = report.records
    assert (record.what, record.state) == ("o/app", "MISSING")
    assert (
        f"records config {first[:12]}, not the pull request's newest config commit"
        f" {newest[:12]}"
    ) in record.text


def test_an_apply_rerun_after_a_committed_refusal_passes(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    config = add_entry(meta)
    refused = take(meta, "app", config, by="refusal", steps=[])
    take(meta, "app", refused)

    report = gate(meta)

    assert report.code == 0
    assert [record.state for record in report.records] == ["OK"]


def test_an_apply_at_a_commit_that_changes_no_config_passes(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    add_entry(meta)
    (meta / "README.md").write_text("The org's config.\n")
    readme = commit_all(meta, "docs: a readme")
    take(meta, "app", readme)

    report = gate(meta)

    assert report.code == 0
    assert [record.state for record in report.records] == ["OK"]


@pytest.mark.xfail(strict=True)
def test_a_snapshot_of_a_commit_the_checkout_lacks_fails(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    add_entry(meta)
    take(meta, "app", "0123456789abcdef0123456789abcdef01234567")

    report = gate(meta)

    assert report.code == 1
    [record] = report.records
    assert (record.what, record.state) == ("o/app", "MISSING")
    assert "records config 0123456789ab, which this checkout lacks" in record.text
