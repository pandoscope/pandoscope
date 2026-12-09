"""The snapshot check's workflow an org's config repository runs (#88, #96)."""

from __future__ import annotations

import base64
import json

import yaml

from pandoscope.org.configpull import SNAPSHOT_GATE
from pandoscope.org.snapshotflow import (
    WORKFLOW,
    Pin,
    check_record,
    tool_pin,
    workflow_text,
)

from .fakes import FakeRun

COMMIT = "1b77b88a2c4e6f8091a3b5c7d9e1f2a4b6c8d0e2"
CONTENTS = ("gh", "api", f"repos/my-org/meta/contents/{WORKFLOW}")


class Dist:
    """An installed distribution: its version and its ``direct_url.json``."""

    def __init__(self, direct: dict[str, object] | None, version: str = "0.6.0"):
        self.version = version
        self.direct = direct

    def read_text(self, filename: str) -> str | None:
        assert filename == "direct_url.json"
        return None if self.direct is None else json.dumps(self.direct)


def test_a_tool_installed_from_git_pins_the_commit_it_was_installed_from() -> None:
    dist = Dist(
        {
            "url": "https://github.com/pandoscope/pandoscope",
            "vcs_info": {"vcs": "git", "commit_id": COMMIT, "requested_revision": "x"},
        }
    )

    pin = tool_pin(FakeRun(), dist)

    assert pin.ref == COMMIT
    assert pin.how.startswith("commit 1b77b88a2c4e, which it was installed from")


def test_a_tool_installed_from_an_index_pins_its_release() -> None:
    assert tool_pin(FakeRun(), Dist(None)).ref == "v0.6.0"


def test_a_tool_installed_from_a_local_checkout_pins_the_commit_it_has_out() -> None:
    dist = Dist({"url": "file:///home/me/pandoscope", "dir_info": {"editable": True}})
    git = FakeRun({("git", "-C", "/home/me/pandoscope", "rev-parse", "HEAD"): COMMIT})

    pin = tool_pin(git, dist)

    assert pin.ref == COMMIT
    assert "/home/me/pandoscope has checked out" in pin.how
    assert "push it" in pin.how


def test_a_local_directory_without_a_commit_falls_back_to_the_release() -> None:
    dist = Dist({"url": "file:///home/me/sdist", "dir_info": {}})
    git = FakeRun(errors={("git",): "command failed (exit 128): not a git repo"})

    pin = tool_pin(git, dist)

    assert pin.ref == "v0.6.0"
    assert "has no commit checked out" in pin.how


def test_the_workflow_runs_status_snapshot_as_the_check_apply_leaves_out() -> None:
    text = workflow_text(Pin(COMMIT, "commit at /home/me/pandoscope"))

    data = yaml.safe_load(text)
    # YAML 1.1 reads the key `on` as true.
    assert data[True] == {"pull_request": None}
    assert data["permissions"] == {"contents": "read"}
    (job,) = data["jobs"].values()
    assert job["name"] == SNAPSHOT_GATE
    checkout, _, check = job["steps"]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"] == {
        "ref": "${{ github.event.pull_request.head.sha }}",
        "fetch-depth": 0,
        "persist-credentials": False,
    }
    assert check["run"] == (
        f"uvx --from git+https://github.com/pandoscope/pandoscope@{COMMIT}"
        " pandoscope status snapshot --meta ."
    )
    # Where the commit came from names a path on the owner's device: not here.
    assert "/home/me" not in text


def contents(text: str) -> str:
    """The contents endpoint's answer for a file holding ``text``."""
    return json.dumps({"content": base64.b64encode(text.encode()).decode()})


PIN = Pin(COMMIT, "commit")


def test_a_config_repository_without_the_workflow_is_manual() -> None:
    run = FakeRun(errors={CONTENTS: "command failed (exit 1)\nNot Found (HTTP 404)"})

    record = check_record("my-org", run, PIN)

    assert record.state == "MANUAL"
    assert "nothing holds a config pull request until apply has run" in record.text
    assert f"add {WORKFLOW} in a config pull request" in record.text
    assert f"pandoscope@{COMMIT} pandoscope status snapshot --meta ." in record.text


def test_a_workflow_without_the_job_is_manual() -> None:
    run = FakeRun({CONTENTS: contents("jobs:\n  lint:\n    name: lint\n")})

    record = check_record("my-org", run, PIN)

    assert record.state == "MANUAL"
    assert f"without a job named {SNAPSHOT_GATE!r}" in record.text


def test_the_workflow_the_bootstrap_writes_is_ok() -> None:
    run = FakeRun({CONTENTS: contents(workflow_text(PIN))})

    assert check_record("my-org", run, PIN).state == "OK"


def test_a_refused_read_is_unread() -> None:
    run = FakeRun(errors={CONTENTS: "command failed (exit 1)\nForbidden (HTTP 403)"})

    record = check_record("my-org", run, PIN)

    assert record.state == "UNREAD"
