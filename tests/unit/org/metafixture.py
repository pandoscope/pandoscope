"""
A config checkout of org ``o`` for status, apply and init (#77).

A real git clone of a local bare repository, so it has an ``origin/HEAD``;
nothing in it reaches a forge.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .forgefake import FakeForge

ORG_YML = """\
org: o
agent: helper-bot
approvers: [human]
repos:
  - name: meta
    kind: docs
    purpose: Org config.
  - name: waybill
    kind: plain
    purpose: Orders.
    direct_pushes: true
  - name: lean
    kind: code
    purpose: A trial project.
"""
CONFS = {
    "repo-settings.conf": """\
ORG="o"
SETTINGS=(
    "has_wiki|false|all"
    "allow_squash_merge|false|all"
)
""",
    "repo-rulesets.conf": """\
ORG="o"
RULESETS=(
    "verified-signatures.json|all"
    "protect-main.json|except:waybill"
    "require-ci-ok.json|except:waybill"
)
""",
    "actions-credentials.conf": """\
ORG="o"
MANAGED_APPS=(
    "o-release-bot"
)
CREDENTIALS=(
    "var|LABELS_SYNC_ENABLED|all|true"
    "var|BOT_MERGE_ENABLED|except:waybill|true"
    "secret|LABELS_TOKEN|all|LABELS_TOKEN"
    "var|DOCS_SITE|only:meta|https://o.example"
)
""",
    "repo-collaborators.conf": """\
ORG="o"
SWITCH="BOT_MERGE_ENABLED"
MANAGED_ROLE="triage"
""",
}
SCRIPTS = (
    "sync-gh-repo-settings.sh",
    "sync-gh-repo-rulesets.sh",
    "sync-gh-actions-credentials.sh",
    "sync-gh-repo-collaborators.sh",
)


# Where the config repository of org o lives on the forge.
CONFIG_URL = "https://github.com/o/meta.git"


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(  # noqa: S603 - a test's own git commands
        ["git", *args],  # noqa: S607
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def make_meta(root: Path, org_yml: str | None = ORG_YML) -> Path:
    """Return a clone of org ``o``'s config repository, its secrets dir laid out."""
    work = root / "meta-work"
    scripts = work / "scripts"
    (scripts / "lib").mkdir(parents=True)
    (scripts / "lib" / "scope.sh").write_text("SYNC_REPOS_CONTRACT=1\n")
    for name, text in CONFS.items():
        (scripts / name).write_text(text)
    for name in SCRIPTS:
        (scripts / name).write_text("#!/usr/bin/env bash\n")
    if org_yml is not None:
        (work / "org.yml").write_text(org_yml)
    (work / ".gitignore").write_text(".secrets/\n")
    git(root, "init", "-q", "-b", "main", str(work))
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "chore: org o's config")
    git(root, "clone", "-q", "--bare", str(work), str(root / "origin.git"))
    meta = root / "meta"
    git(root, "clone", "-q", str(root / "origin.git"), str(meta))
    # origin names the config repository on the forge, o/meta;
    # git reaches it at the local bare repository.
    git(meta, "config", "remote.origin.url", CONFIG_URL)
    git(meta, "config", f"url.{root / 'origin.git'}.insteadOf", CONFIG_URL)
    (meta / ".secrets").mkdir()
    (meta / ".secrets" / "LABELS_TOKEN").write_text("t\n")
    return meta


def commit_all(meta: Path, message: str) -> str:
    """Commit everything in ``meta``; return the new commit."""
    git(meta, "add", "-A")
    git(meta, "commit", "-q", "-m", message)
    return git(meta, "rev-parse", "HEAD")


def open_config_pull(
    meta: Path, forge: FakeForge, *, approved: bool = True, branch: str = "config-lean"
) -> None:
    """
    Put ``meta`` on the branch of an open config pull request, as the owner would.

    The fake forge holds the pull request, the default branch's newest commit,
    and, when ``approved``, an approver's approving review of the branch's commit.
    A checkout already on that branch is left as it is.
    """
    if git(meta, "branch", "--show-current") != branch:
        git(meta, "switch", "-q", "-c", branch)
    forge.default_head = git(meta, "rev-parse", "origin/main")
    if any(pull["head"]["ref"] == branch for pull in forge.pulls):
        return
    number = len(forge.pulls) + 1
    forge.pulls.append(
        {
            "number": number,
            "html_url": f"https://github.com/o/meta/pull/{number}",
            "head": {"ref": branch},
        }
    )
    if approved:
        forge.reviews[number] = [
            {
                "user": {"login": "human"},
                "state": "APPROVED",
                "commit_id": git(meta, "rev-parse", "HEAD"),
            }
        ]
