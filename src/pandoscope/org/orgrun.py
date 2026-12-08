"""What one run of ``apply org`` works with: its tools, its source, its plan."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from pandoscope.org.account import Acting
from pandoscope.org.apply import Show
from pandoscope.org.approval import Ask
from pandoscope.org.configpull import ConfigPull
from pandoscope.org.forge import Run
from pandoscope.org.member import ConfigCommit, Member
from pandoscope.org.orgconf import OrgConf
from pandoscope.org.orgconfs import render_confs, write_confs
from pandoscope.org.orgstatus import OrgConfig
from pandoscope.org.ownreconcile import SECRETS_DIR
from pandoscope.org.reconcile import Exec
from pandoscope.org.records import Record
from pandoscope.org.reposync import StepReport
from pandoscope.org.seed import Stamp

# Creates the release bot: org, the app's name and the secrets directory in,
# its record out (``botflow.create_release_bot``).
CreateBot = Callable[[str, str, Path], dict[str, Any]]


@dataclass(frozen=True)
class Tools:
    """What ``apply org`` runs with besides the config and the account."""

    git: Run
    exec_: Exec
    stamp: Stamp
    workdir: Path
    now: Callable[[], datetime]
    show: Show
    ask: Ask | None
    create_bot: CreateBot


@dataclass(frozen=True)
class RepoPlan:
    """One repository: live as read, its drift, its planned steps and records."""

    member: Member
    live: dict[str, Any]
    drift: list[Record]
    planned: list[StepReport]
    records: list[Record]


@dataclass(frozen=True)
class Source:
    """Where the config comes from: a commit and its pull request, or neither."""

    commit: ConfigCommit | None
    pull: ConfigPull | None

    @property
    def sha(self) -> str:
        """The config commit, or ``bootstrap`` for the directory init org wrote."""
        return self.commit.sha if self.commit else "bootstrap"


def member_of(config: OrgConfig, name: str) -> Member:
    """Return the member repository ``name`` of ``config``'s org."""
    repo = next(repo for repo in config.plan if repo.name == name)
    return Member(
        config.org, repo, config.agent, config.meta, config.plan, config.approvers
    )


def confs_of(
    config: OrgConfig, account: Acting, workdir: Path
) -> tuple[OrgConf, dict[str, str]]:
    """The confs generated from the org file, their state in the secrets directory."""
    org, meta = config.org, config.meta
    confs = render_confs(org, config.section, config.plan, meta)
    state = meta / SECRETS_DIR / "state"
    conf, env = write_confs(workdir / "confs", confs, meta, state)
    env.update(account.env)
    return conf, env
