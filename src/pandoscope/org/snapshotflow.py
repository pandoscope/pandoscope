"""
The snapshot check's workflow in an org's config repository (#88, #96).

``status snapshot`` (``snapshotgate``) holds a config pull request until it
carries the snapshots of a finished ``apply`` of its newest config. The
config repository runs it on each pull request as the job
``configpull.SNAPSHOT_GATE``, which ``apply`` leaves out of its gate. The
bootstrap of ``apply org`` commits this workflow with the org's first config;
without it nothing holds a config pull request until ``apply`` has run, and
a merge bot may merge it first (the third real run of #96).

The workflow installs ``pandoscope`` from its public repository, pinned to
what the running tool was installed from (``tool_pin``).
"""

from __future__ import annotations

import base64
import binascii
import json
import subprocess
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Protocol
from urllib.parse import unquote, urlparse

import yaml

from pandoscope import __version__
from pandoscope.org.bootstrap import CONFIG
from pandoscope.org.configpull import SNAPSHOT_GATE
from pandoscope.org.forge import Run
from pandoscope.org.records import Record

WORKFLOW = ".github/workflows/snapshot.yml"
# Where the workflow installs the tool from.
SOURCE = "git+https://github.com/pandoscope/pandoscope"
# The actions it uses, pinned by commit as the template's workflows pin them.
CHECKOUT = "actions/checkout@df4cb1c069e1874edd31b4311f1884172cec0e10 # v6"
SETUP_UV = "astral-sh/setup-uv@fac544c07dec837d0ccb6301d7b5580bf5edae39 # v8.2.0"


class Distribution(Protocol):
    """What ``tool_pin`` reads of the installed distribution."""

    @property
    def version(self) -> str:
        """The distribution's version."""
        ...

    def read_text(self, filename: str) -> str | None:
        """A file of its metadata, None when it has none."""
        ...


@dataclass(frozen=True)
class Pin:
    """
    The ref of pandoscope's repository the workflow installs, and where it is from.

    ``ref`` is a release's tag or a full commit hash; ``how`` says, for the
    plan, which of them and why. ``how`` may name a path on the owner's device,
    so it goes on the plan only, never into the workflow.
    """

    ref: str
    how: str


def tool_pin(git: Run, dist: Distribution | None = None) -> Pin:
    """
    Return what the running ``pandoscope`` was installed from, as a ref to pin.

    The installed distribution's ``direct_url.json`` (PEP 610) says it:
    installed from a git URL, the commit it was installed from (its
    ``vcs_info.commit_id``); from a local directory, the commit that directory
    has checked out; from an index, which leaves no such file, the release
    ``v<version>``. ``dist`` None reads the installed distribution.
    A version that is not a release, such as one installed from an archive,
    pins the tag of its version: the plan says so.
    """
    if dist is None:
        try:
            dist = metadata.distribution("pandoscope")
        except metadata.PackageNotFoundError:
            return Pin(f"v{__version__}", f"release v{__version__}: not installed")
    tag = f"v{dist.version}"
    text = dist.read_text("direct_url.json")
    if text is None:
        return Pin(tag, f"release {tag}, which it was installed as")
    try:
        direct = json.loads(text)
    except json.JSONDecodeError:
        return Pin(tag, f"release {tag}: its direct_url.json does not parse")
    url = str(direct.get("url", ""))
    vcs = direct.get("vcs_info")
    if isinstance(vcs, dict) and isinstance(vcs.get("commit_id"), str):
        commit = vcs["commit_id"]
        return Pin(commit, f"commit {commit[:12]}, which it was installed from")
    if isinstance(direct.get("dir_info"), dict) and url.startswith("file://"):
        path = Path(unquote(urlparse(url).path))
        try:
            commit = git(["git", "-C", str(path), "rev-parse", "HEAD"], None).strip()
        except (RuntimeError, OSError, subprocess.SubprocessError):
            return Pin(tag, f"release {tag}: {path} has no commit checked out")
        return Pin(
            commit,
            f"commit {commit[:12]}, which {path} has checked out:"
            " push it before a pull request runs the check",
        )
    return Pin(tag, f"release {tag}, the version it was installed as")


def workflow_text(pin: Pin) -> str:
    """
    Return the workflow that runs ``status snapshot`` on every pull request.

    The job is named ``configpull.SNAPSHOT_GATE``. It checks out the pull
    request's head, not the merge commit, with the whole history and every
    branch, since ``status snapshot`` starts the pull request's range at the
    merge base of that head and ``origin/$GITHUB_BASE_REF``; it needs no
    credential, so the checkout keeps none. ``pin.how`` stays out of it.
    """
    kind = "release" if pin.ref.startswith("v") else "commit"
    return f"""\
# pandoscope's snapshot check (pandoscope/pandoscope#88), as the bootstrap of
# `pandoscope apply org` wrote it: a config pull request stays red under the
# check "{SNAPSHOT_GATE}" until it carries the snapshots of a finished apply of
# its newest config. Pinned to the pandoscope {kind} that wrote it.
name: Snapshot

on:
  pull_request:

permissions:
  contents: read

jobs:
  snapshot:
    name: "{SNAPSHOT_GATE}"
    runs-on: ubuntu-latest
    steps:
      # The head with the whole history: status snapshot compares it with
      # origin/$GITHUB_BASE_REF from their merge base.
      - uses: {CHECKOUT}
        with:
          ref: ${{{{ github.event.pull_request.head.sha }}}}
          fetch-depth: 0
          persist-credentials: false

      - uses: {SETUP_UV}

      - name: Check the snapshots of the pull request
        run: uvx --from {SOURCE}@{pin.ref} pandoscope status snapshot --meta .
"""


def check_record(org: str, run: Run, pin: Pin) -> Record:
    """
    Return how ``org``'s config repository on the forge holds the snapshot check.

    OK when its default branch holds ``WORKFLOW`` with a job named
    ``configpull.SNAPSHOT_GATE``; MANUAL, naming the remedy, when it does not;
    UNREAD when the forge does not answer.
    """
    what = f"{org} snapshot check"
    path = f"repos/{org}/{CONFIG}/contents/{WORKFLOW}"
    try:
        answer = run(["gh", "api", path], None)
    except RuntimeError as error:
        if "HTTP 404" not in str(error):
            reason = str(error).splitlines()[-1]
            return Record(what, "UNREAD", f"not read: {reason}", grade="unknown")
        return Record(
            what, "MANUAL", _missing(org, pin, "holds no"), "present", "absent"
        )
    if SNAPSHOT_GATE in _job_names(answer):
        text = f"{org}/{CONFIG} runs {SNAPSHOT_GATE} on every pull request ({WORKFLOW})"
        return Record(what, "OK", text, "present", "present")
    lacks = f"holds {WORKFLOW} without a job named {SNAPSHOT_GATE!r}, so it holds no"
    return Record(what, "MANUAL", _missing(org, pin, lacks), "present", "no such job")


def _missing(org: str, pin: Pin, lacks: str) -> str:
    """Say what lacking the workflow means and what to do."""
    return (
        f"{org}/{CONFIG} {lacks} snapshot check: nothing holds a config pull"
        f" request until apply has run; add {WORKFLOW} in a config pull request,"
        f" a job named {SNAPSHOT_GATE!r} that runs on pull_request, checks out the"
        " head with fetch-depth: 0 and runs"
        f" `uvx --from {SOURCE}@{pin.ref} pandoscope status snapshot --meta .`"
        " (the bootstrap of apply org writes it so)"
    )


def _job_names(answer: str) -> list[str]:
    """Return the job names of the workflow the contents endpoint answered with."""
    try:
        encoded = json.loads(answer).get("content", "")
        data = yaml.safe_load(base64.b64decode(encoded).decode())
    except (ValueError, binascii.Error, yaml.YAMLError, AttributeError):
        return []
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, dict):
        return []
    return [
        str(job.get("name", key)) for key, job in jobs.items() if isinstance(job, dict)
    ]
