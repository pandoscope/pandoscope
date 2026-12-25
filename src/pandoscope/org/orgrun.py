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
from pandoscope.org.bootstrap import CONFIG
from pandoscope.org.configpull import ConfigPull
from pandoscope.org.forge import Run
from pandoscope.org.member import ConfigCommit, Member
from pandoscope.org.orgstatus import OrgConfig
from pandoscope.org.reconcilers import Reconcilers, org_reconcilers
from pandoscope.org.records import Record
from pandoscope.org.reposync import UNSTAMPED_MAIN, StepReport
from pandoscope.org.seed import Stamp

# Creates the release bot: org, the app's name, the secrets directory and the
# permissions org.yml names in, its record out (``botflow.create_release_bot``).
CreateBot = Callable[[str, str, Path, dict[str, str]], dict[str, Any]]


@dataclass(frozen=True)
class Tools:
    """What ``apply org`` runs with besides the config and the account."""

    git: Run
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
    """
    Where the config comes from: a commit and its pull request, or neither.

    ``finishing`` is a run from the default branch of a clone of meta while no
    ``snapshot/org.yml`` is committed: it finishes the bootstrap (``orgapply``).
    """

    commit: ConfigCommit | None
    pull: ConfigPull | None
    finishing: bool = False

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


def config_unstamped(repos: list[RepoPlan]) -> bool:
    """
    Whether meta's main, as the plan read it, lacks the stamp its entry declares.

    The bootstrap and its finish commit nothing into such a meta (#53).
    """
    return any(
        report.step == "first commit" and report.state in UNSTAMPED_MAIN
        for item in repos
        if item.member.repo.name == CONFIG
        for report in item.planned
    )


def reconcilers_of(config: OrgConfig, account: Acting) -> Reconcilers:
    """The org's own reconcilers on what its org file declares, as ``account``."""
    return org_reconcilers(
        config.org,
        config.section,
        config.plan,
        config.meta,
        account.run,
        agent=config.agent,
    )
