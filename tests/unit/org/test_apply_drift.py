"""
``apply repo`` on live drift from the committed snapshot, against the fakes (#77).

Drift in what the run would write is DRIFT and refuses before any write;
drift elsewhere is a NOTE, and apply goes on (``drift.managed``).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from pandoscope.org.drift import managed
from pandoscope.org.forge import run as local_git
from pandoscope.org.member import resolve, uncommitted
from pandoscope.org.orgconf import read_org_conf
from pandoscope.org.snapshot import Difference

from .forgefake import FakeForge, LiveRepo
from .metafixture import commit_all, make_meta
from .test_apply import Run, applied, snapshot_of


def test_drift_in_what_the_run_writes_refuses_and_updates_the_snapshot(
    tmp_path: Path,
) -> None:
    meta, forge = applied(tmp_path)
    forge.repos["lean"].variables["LABELS_SYNC_ENABLED"] = "false"
    writes = len(forge.writes())

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 1
    drift = next(r for r in run.records() if r.state == "DRIFT")
    assert drift.what == "o/lean variables LABELS_SYNC_ENABLED"
    assert (drift.desired, drift.observed) == ("true", "false")
    assert len(forge.writes()) == writes
    assert all("--dry-run" in cmd for cmd, _ in run.exec.calls)
    assert snapshot_of(meta)["variables"] == {"LABELS_SYNC_ENABLED": "false"}
    taken = snapshot_of(meta)["taken"]
    assert isinstance(taken, dict)
    assert taken["by"] == "refusal"
    assert uncommitted(meta, local_git) == [" M snapshot/lean.yml"]


def test_drift_in_what_config_does_not_manage_is_a_note(tmp_path: Path) -> None:
    meta, forge = applied(tmp_path)
    forge.repos["lean"].variables["EXTRA"] = "1"

    run = Run(meta, forge, tmp_path / "w", confirm=None)

    assert ("o/lean variables EXTRA", "NOTE") in run.states()
    assert "DRIFT" not in [state for _, state in run.states()]
    assert run.code == 0, run.states()


@pytest.mark.parametrize(
    ("scope", "state", "code"),
    [("except:waybill", "DRIFT", 1), ("except:waybill,lean", "NOTE", 0)],
)
def test_a_collaborator_is_drift_only_where_the_collaborators_sync_holds_roles(
    tmp_path: Path, scope: str, state: str, code: int
) -> None:
    """
    Finding 5 of the fourth sonnet review of #86: every collaborator was drift.

    The sync holds roles only on a private repository that carries the switch
    variable (``ownreconcile.holds_roles``).
    """
    meta, forge = make_meta(tmp_path), FakeForge()
    conf = meta / "scripts" / "actions-credentials.conf"
    if scope != "except:waybill":
        conf.write_text(conf.read_text().replace("except:waybill|", f"{scope}|"))
        commit_all(meta, "chore: scope the switch")
    assert Run(meta, forge, tmp_path / "w0").code == 0
    commit_all(meta, "chore(snapshot): o/lean after apply")
    forge.repos["lean"].collaborators["outsider"] = "write"

    run = Run(meta, forge, tmp_path / "w", confirm=None)

    assert ("o/lean collaborators outsider", state) in run.states()
    assert run.code == code, run.states()


def test_a_repo_created_outside_the_tool_is_drift(tmp_path: Path) -> None:
    meta, forge = make_meta(tmp_path), FakeForge()
    forge.repos["lean"] = LiveRepo("lean", True, "A trial project.", ["main"])
    forge.hold_stamp("lean")

    run = Run(meta, forge, tmp_path / "w")

    assert run.code == 1
    drift = next(r for r in run.records() if r.state == "DRIFT")
    assert "created outside the tool" in drift.text
    assert forge.writes() == []
    assert snapshot_of(meta)["present"] is True


def drop_secret(meta: Path) -> None:
    """Commit a snapshot that lacks the secret LABELS_TOKEN live holds."""
    path = meta / "snapshot" / "lean.yml"
    data = yaml.safe_load(path.read_text())
    del data["secrets"]["LABELS_TOKEN"]
    path.write_text(yaml.safe_dump(data))
    commit_all(meta, "chore(snapshot): o/lean without its secret")


@pytest.mark.parametrize(
    ("change", "state", "code"),
    [
        (
            lambda meta, forge: forge.repos["lean"].secrets.update(
                {"LABELS_TOKEN": "2026-12-01T09:00:00Z"}
            ),
            "NOTE",
            0,
        ),
        (lambda meta, forge: drop_secret(meta), "NOTE", 0),
        (lambda meta, forge: forge.repos["lean"].secrets.clear(), "DRIFT", 1),
    ],
    ids=["update time changed", "snapshot lacked it", "deleted on live"],
)
def test_a_scoped_secret_is_drift_only_when_live_lacks_what_the_snapshot_holds(
    tmp_path: Path,
    change: Callable[[Path, FakeForge], object],
    state: str,
    code: int,
) -> None:
    """
    Finding 1 of the fourth sonnet review of #86: a new update time refused apply.

    The credentials sync sets a secret live lacks and leaves one that exists
    alone (DECISION:SEC in ownreconcile.py), so only a missing one is what
    apply would write.
    """
    meta, forge = applied(tmp_path)
    change(meta, forge)

    run = Run(meta, forge, tmp_path / "w", confirm=None)

    drift = [
        record
        for record in run.records()
        if record.what == "o/lean secrets LABELS_TOKEN"
        and record.text.startswith("the snapshot has ")
    ]
    assert [record.state for record in drift] == [state]
    assert run.code == code, run.states()


def test_a_declared_variable_outside_its_scope_is_drift_and_refuses(
    tmp_path: Path,
) -> None:
    """
    Finding 0 of the mythos review of #86: the scope alone made it a NOTE.

    The credentials sync deletes a declared variable on a repository its scope
    excludes, so a run of apply writes it there too. DOCS_SITE is ``only:meta``.
    """
    meta, forge = applied(tmp_path)
    forge.repos["lean"].variables["DOCS_SITE"] = "https://elsewhere.example"
    writes = len(forge.writes())

    run = Run(meta, forge, tmp_path / "w")

    assert ("o/lean variables DOCS_SITE", "DRIFT") in run.states()
    assert run.code == 1, run.states()
    assert len(forge.writes()) == writes
    assert all("--dry-run" in cmd for cmd, _ in run.exec.calls)


def test_a_declared_ruleset_outside_its_scope_is_managed(tmp_path: Path) -> None:
    """
    Finding 0 of the mythos review of #86, for rulesets.

    The rulesets sync deletes a declared ruleset on a repository its scope
    excludes: protect-main is ``except:waybill``. A name no conf declares
    stays a NOTE.
    """
    meta = make_meta(tmp_path)
    waybill = resolve("waybill", str(meta))
    conf = read_org_conf(meta)

    def placed(name: str) -> Difference:
        return Difference("rulesets", name, None, {"enforcement": "active"})

    assert managed(conf, waybill, placed("protect-main"))
    assert not managed(conf, waybill, placed("someone-elses"))
