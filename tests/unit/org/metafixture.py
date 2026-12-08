"""
A config checkout of org ``o`` for status, apply and init (#77).

A real git clone of a local bare repository, so it has an ``origin/HEAD``;
nothing in it reaches a forge.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from pandoscope.org.configpull import AGGREGATE, MERGE_APPROVAL, SNAPSHOT_GATE

if TYPE_CHECKING:
    from .forgefake import FakeForge

# The checks on a config pull request's head when the owner runs apply:
# approve last (#113), so only those apply leaves out are red.
BEFORE_APPROVAL = {
    "lint": "success",
    MERGE_APPROVAL: "failure",
    SNAPSHOT_GATE: "failure",
    AGGREGATE: "failure",
}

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


# The agent's public SSH signing key, as the forge lists it (an example, no real key).
AGENT_KEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleAgentSigningKeyForTests0000 helper-bot"
)
# The agent's id on the forge, and the noreply address the stamp commit carries.
AGENT_ID = 4242
AGENT_IDENTITY = f"helper-bot <{AGENT_ID}+helper-bot@users.noreply.github.com>"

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
    (scripts / "lib" / "scope.sh").write_text("SYNC_REPOS_CONTRACT=2\n")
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
    # The agent's signing key on the owner's device (signer.AGENT_GITCONFIG).
    key = meta / ".secrets" / "agent_signing.pub"
    key.write_text(f"{AGENT_KEY}\n")
    (meta / ".secrets" / "agent.gitconfig").write_text(
        f"[gpg]\n\tformat = ssh\n[user]\n\tsigningkey = {key}\n"
    )
    return meta


def commit_all(meta: Path, message: str) -> str:
    """Commit everything in ``meta``; return the new commit."""
    git(meta, "add", "-A")
    git(meta, "commit", "-q", "-m", message)
    return git(meta, "rev-parse", "HEAD")


def open_config_pull(
    meta: Path,
    forge: FakeForge,
    *,
    checks: dict[str, str] | None = None,
    branch: str = "config-lean",
) -> None:
    """
    Put ``meta`` on the pushed branch of an open config pull request.

    The fake forge holds the pull request, its head (the checkout's HEAD),
    the default branch's newest commit, and the checks on the head:
    ``checks`` maps a check's name to ``success``, ``failure`` or ``pending``;
    by default as they stand when the owner runs apply (approve last, #113):
    a test check green, the checks apply leaves out red.
    A checkout already on that branch keeps it; the pull request's head
    moves to its HEAD, as a push would, with the same checks.
    """
    if git(meta, "branch", "--show-current") != branch:
        git(meta, "switch", "-q", "-c", branch)
    forge.default_head = git(meta, "rev-parse", "origin/main")
    head = git(meta, "rev-parse", "HEAD")
    pull = next((pull for pull in forge.pulls if pull["head"]["ref"] == branch), None)
    if pull is None:
        number = len(forge.pulls) + 1
        pull = {
            "number": number,
            "html_url": f"https://github.com/o/meta/pull/{number}",
            "head": {"ref": branch},
            "checks": dict(BEFORE_APPROVAL) if checks is None else checks,
        }
        forge.pulls.append(pull)
    pull["head"]["sha"] = head
    forge.checks.setdefault(head, dict(pull["checks"]))
