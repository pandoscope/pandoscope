"""``status snapshot``: a config pull request carries its snapshots (#88)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.org import snapshot
from pandoscope.org.forge import run as local_git
from pandoscope.org.records import Record
from pandoscope.org.snapshotgate import ORG_SNAPSHOT, GateReport, snapshot_gate

from .metafixture import ORG_YML, commit_all, git, make_meta
from .orgfake import ORG_SECTION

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
    org: bool = True,
) -> str:
    """Commit the snapshots an ``apply org`` of ``config`` wrote; return its commit."""
    taken = {
        "by": by,
        "config": config,
        "at": "2026-12-04T10:00:00Z",
        "login": "principal",
        "steps": FINISHED if steps is None else steps,
    }
    snapshot.write(meta, name, {"present": True}, taken)
    if org:
        # apply org writes the org's own snapshot beside each repository's.
        snapshot.write(meta, ORG_SNAPSHOT, {"present": True}, taken)
    return commit_all(meta, f"chore(snapshot): {name}")


def entries(report: GateReport) -> list[Record]:
    """The report's records of member repositories, the org's own left out."""
    return [record for record in report.records if record.what != "o org"]


def gate(meta: Path, base: str = "origin/main") -> GateReport:
    return snapshot_gate(meta, base, git=local_git)


def test_an_added_entry_with_the_snapshot_of_its_config_passes(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    config = add_entry(meta)
    take(meta, "app", config)

    report = gate(meta)

    assert report.code == 0
    assert [(record.what, record.state) for record in entries(report)] == [
        ("o/app", "OK")
    ]


def test_an_added_entry_without_its_snapshot_fails_naming_it(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    add_entry(meta)

    report = gate(meta)

    assert report.code == 1
    [record] = entries(report)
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
    [record] = entries(report)
    assert (record.what, record.state) == ("o/lean", "MISSING")
    assert "snapshot/lean.yml is not part of the pull request" in record.text


def test_the_snapshot_of_a_refusal_on_drift_fails(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    config = add_entry(meta)
    take(meta, "app", config, by="refusal", steps=[])

    report = gate(meta)

    assert report.code == 1
    [record] = entries(report)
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
    [record] = entries(report)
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
    [record] = entries(report)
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
    assert [record.state for record in entries(report)] == ["OK"]


def test_an_apply_at_a_commit_that_changes_no_config_passes(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    add_entry(meta)
    (meta / "README.md").write_text("The org's config.\n")
    readme = commit_all(meta, "docs: a readme")
    take(meta, "app", readme)

    report = gate(meta)

    assert report.code == 0
    assert [record.state for record in entries(report)] == ["OK"]


def test_a_snapshot_of_a_commit_the_checkout_lacks_fails(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    add_entry(meta)
    take(meta, "app", "0123456789abcdef0123456789abcdef01234567")

    report = gate(meta)

    assert report.code == 1
    [record] = entries(report)
    assert (record.what, record.state) == ("o/app", "MISSING")
    assert "records config 0123456789ab, which this checkout lacks" in record.text


def test_a_pull_request_that_changes_only_snapshots_passes(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    take(meta, "lean", git(meta, "rev-parse", "HEAD"))

    report = gate(meta)

    assert (report.code, report.records) == (0, [])


def test_an_org_file_written_another_way_changes_no_entry(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    flow = (
        "org: o\n"
        "agent: helper-bot\n"
        "approvers: [human]\n"
        "repos:\n"
        "  - {name: meta, kind: docs, purpose: Org config.}\n"
        "  - {name: waybill, kind: plain, purpose: Orders., direct_pushes: true}\n"
        "  - {name: lean, kind: code, purpose: A trial project., private: true}\n"
    )
    (meta / "org.yml").write_text(flow)
    commit_all(meta, "style: the org file in flow style")

    report = gate(meta)

    assert (report.code, report.records) == (0, [])


def test_a_commit_that_changes_no_config_after_the_snapshot_passes(
    tmp_path: Path,
) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    config = add_entry(meta)
    take(meta, "app", config)
    (meta / "README.md").write_text("The org's config.\n")
    commit_all(meta, "docs: a readme")

    report = gate(meta)

    assert report.code == 0
    assert [record.state for record in entries(report)] == ["OK"]


def test_the_first_org_file_needs_the_snapshot_of_every_entry(tmp_path: Path) -> None:
    meta = make_meta(tmp_path, org_yml=None)
    on_branch(meta)
    (meta / "org.yml").write_text(ORG_YML)
    config = commit_all(meta, "feat: the org's first org file")
    take(meta, "lean", config)

    report = gate(meta)

    assert report.code == 1
    assert [(record.what, record.state) for record in entries(report)] == [
        ("o/meta", "MISSING"),
        ("o/waybill", "MISSING"),
        ("o/lean", "OK"),
    ]
    assert "which adds the entry" in report.records[0].text


def test_a_settings_file_change_is_a_note(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    conf = meta / "scripts" / "repo-settings.conf"
    conf.write_text(conf.read_text().replace("has_wiki|false", "has_wiki|true"))
    commit_all(meta, "feat: wikis on")

    report = gate(meta)

    assert report.code == 0
    [record] = entries(report)
    assert (record.what, record.state) == ("scripts/repo-settings.conf", "NOTE")
    assert "the org's settings files changed" in record.text


def test_a_change_of_the_org_files_approvers_needs_the_org_s_snapshot(
    tmp_path: Path,
) -> None:
    """
    Approvers apply to every repository: an apply org writes them, then merges.

    So in a config repository whose org file holds the org section, which
    ``apply org`` applies.
    """
    meta = make_meta(tmp_path, ORG_YML + ORG_SECTION)
    on_branch(meta)
    org_file = meta / "org.yml"
    org_file.write_text(org_file.read_text().replace("[human]", "[human, other]"))
    commit_all(meta, "feat: a second approver")

    report = gate(meta)

    assert report.code == 1
    [record] = report.records
    assert (record.what, record.state) == ("o org", "MISSING")
    assert "snapshot/org.yml is not part of the pull request" in record.text
    assert "pandoscope apply org --meta" in record.text


def test_a_change_of_the_org_file_passes_with_the_org_s_snapshot(
    tmp_path: Path,
) -> None:
    meta = make_meta(tmp_path, ORG_YML + ORG_SECTION)
    on_branch(meta)
    org_file = meta / "org.yml"
    org_file.write_text(org_file.read_text() + "# A comment changes the file too.\n")
    config = commit_all(meta, "docs: a comment in the org file")
    snapshot.write(
        meta,
        ORG_SNAPSHOT,
        {"present": True},
        {
            "by": "apply",
            "config": config,
            "at": "2026-12-09T10:00:00Z",
            "login": "principal",
            "steps": [],
        },
    )
    commit_all(meta, "chore(snapshot): org")

    report = gate(meta)

    assert report.code == 0
    assert [(record.what, record.state) for record in report.records] == [
        ("o org", "OK")
    ]


def test_without_an_org_section_a_change_of_the_org_file_needs_no_org_snapshot(
    tmp_path: Path,
) -> None:
    """
    Finding 3 of the sonnet review of #130: apply org refuses such a config.

    So no snapshot/org.yml can ever come; the config's own reconcilers apply it.
    """
    meta = make_meta(tmp_path)
    on_branch(meta)
    org_file = meta / "org.yml"
    org_file.write_text(org_file.read_text() + "# A comment changes the file too.\n")
    commit_all(meta, "docs: a comment in the org file")

    report = gate(meta)

    assert (report.code, report.records) == (0, [])


def test_without_an_org_section_a_change_of_the_approvers_is_a_note(
    tmp_path: Path,
) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    org_file = meta / "org.yml"
    org_file.write_text(org_file.read_text().replace("[human]", "[human, other]"))
    commit_all(meta, "feat: a second approver")

    report = gate(meta)

    assert report.code == 0
    [record] = report.records
    assert (record.what, record.state) == ("org.yml", "NOTE")
    assert "the org file's approvers changed" in record.text


def test_a_base_git_does_not_know_is_refused_naming_the_fetch(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)

    with pytest.raises(ValueError, match="does not know origin/release") as refused:
        gate(meta, base="origin/release")

    assert "fetch it" in str(refused.value)


def test_a_base_that_shares_no_history_is_refused_naming_the_fetch(
    tmp_path: Path,
) -> None:
    # A shallow CI checkout: the base is there, the commits that join it are not.
    meta = make_meta(tmp_path)
    on_branch(meta)
    empty_tree = git(meta, "hash-object", "-t", "tree", "/dev/null")
    apart = git(meta, "commit-tree", empty_tree, "-m", "apart")
    git(meta, "update-ref", "refs/remotes/origin/apart", apart)

    with pytest.raises(ValueError, match="share no commit") as refused:
        gate(meta, base="origin/apart")

    assert "whole history" in str(refused.value)


def test_a_head_without_an_org_file_is_refused(tmp_path: Path) -> None:
    meta = make_meta(tmp_path, org_yml=None)
    on_branch(meta)

    with pytest.raises(ValueError, match=r"has no org\.yml at"):
        gate(meta)


def test_an_org_file_that_does_not_parse_is_refused(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    on_branch(meta)
    (meta / "org.yml").write_text("org: o\nrepos: [\n")
    commit_all(meta, "feat: a broken org file")

    with pytest.raises(ValueError, match=r"org\.yml at [0-9a-f]+ in .*: "):
        gate(meta)
