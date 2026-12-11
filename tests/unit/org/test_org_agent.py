"""
The org's agent: a member of the org, then a writer on every repository (#96).

In the second real run of ``apply org`` the agent had to accept its invitation
to the org before anything worked for it, and no step granted it write, so
every repository's check said MISSING.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.org.orgconf import OrgConf
from pandoscope.org.syncreport import Result

from .orgfake import OrgForge
from .synchelp import collaborators, context, forge_of, log
from .test_apply_org import apply, ready
from .test_status_org import fresh, status

ACCEPT = "gh api -X PATCH user/memberships/orgs/o -f state=active"


def sync(forge: OrgForge, *, dry_run: bool = False) -> Result:
    """The collaborators reconciler for org ``o``, its agent ``helper-bot``."""
    declared = OrgConf("o", [], [], "BOT_MERGE_ENABLED", "triage", "helper-bot")
    return collaborators(declared, context(forge, private=("vault",)), dry_run)


def agent_org(state: str | None = "active") -> OrgForge:
    """``webapp`` public, ``vault`` private and switched; the base permission read."""
    forge = forge_of(("webapp", False, 101), ("vault", True, 102))
    forge.repos["vault"].variables["BOT_MERGE_ENABLED"] = "true"
    forge.base_permission = "read"
    if state is not None:
        forge.members["helper-bot"] = "member"
    if state == "pending":
        forge.pending.add("helper-bot")
    return forge


def test_an_active_agent_gets_write_on_every_repository_above_the_ceiling() -> None:
    forge = agent_org()

    result = sync(forge)

    assert result.code == 0, result.lines
    assert log(forge).splitlines() == [
        "api PUT repos/o/webapp/collaborators/helper-bot -f permission=push",
        "api PUT repos/o/vault/collaborators/helper-bot -f permission=push",
    ]
    assert "FIXED   vault helper-bot: read, declared write (the org's agent)" in (
        result.lines
    )
    # The switched repository's ceiling leaves the agent at write.
    assert forge.repos["vault"].collaborators["helper-bot"] == "push"
    assert sync(forge).code == 0
    assert len(forge.writes()) == 2


def test_a_dry_run_says_it_would_grant_the_agent_write() -> None:
    forge = agent_org()

    result = sync(forge, dry_run=True)

    assert result.code == 1
    assert (
        "DRIFT   webapp helper-bot: read, declared write (the org's agent) (would fix)"
        in result.lines
    )
    assert forge.writes() == []


@pytest.mark.parametrize("state", ["pending", None])
def test_before_the_agent_is_an_active_member_nothing_is_granted(
    state: str | None,
) -> None:
    forge = agent_org(state)

    result = sync(forge)

    assert result.code == 0, result.lines
    assert forge.writes() == []
    assert "webapp helper-bot: write waits on its membership of o" in result.lines


def test_an_invitation_to_a_repository_not_accepted_is_the_agent_s_step() -> None:
    forge = agent_org()
    forge.repos["vault"].invited = ["helper-bot"]

    result = sync(forge)

    assert result.code == 1
    assert (
        "MANUAL  vault helper-bot: invited with write and has not accepted:"
        " a person's step, run as helper-bot:"
        " `gh api -X PATCH user/repository_invitations/40`"
    ) in result.lines
    assert "vault/collaborators" not in log(forge)


@pytest.mark.parametrize(
    ("state", "line"),
    [
        ("active", "OK       o agent: helper-bot is a member of o"),
        (
            "pending",
            "MANUAL   o agent: helper-bot is invited to o and has not accepted:"
            f" a person's step, run as helper-bot: `{ACCEPT}`;"
            " its write on o's repositories follows",
        ),
        (
            None,
            "CHANGE   o agent: would invite helper-bot as a member of o;"
            " helper-bot then accepts the invitation",
        ),
    ],
)
def test_status_org_reads_the_agent_s_membership(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], state: str | None, line: str
) -> None:
    meta, forge = fresh(tmp_path)
    if state is None:
        del forge.members["helper-bot"]
    if state == "pending":
        forge.pending.add("helper-bot")

    _, lines = status(meta, forge, capsys)

    assert line in lines


def test_apply_org_invites_an_agent_not_invited_and_names_its_step_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)
    ready(meta)
    del forge.members["helper-bot"]

    code, lines = apply(meta, forge, capsys)

    assert code == 1
    assert ("gh", "api", "-X", "PUT", "orgs/o/memberships/helper-bot") == (
        next(cmd for cmd in forge.writes() if "orgs/o/memberships/helper-bot" in cmd)[
            :5
        ]
    )
    assert (
        "o/lean reconcile: will grant helper-bot write, once it is an active member"
        " of o (the org file's agent)"
    ) in lines
    result = lines[lines.index("result:") + 1 :]
    assert "DONE     o agent: invited helper-bot as a member of o" in result
    assert any(
        line.startswith("MANUAL   o agent:") and ACCEPT in line for line in result
    )
    # No repository says MISSING for the write the membership holds back:
    # one NOTE for the org says it.
    assert not any("it needs write" in line for line in result)
    waits = [line for line in result if "waits on its membership" in line]
    assert len(waits) == 1, waits
    assert waits[0].startswith("NOTE     o agent access: on meta, lean,")
    assert not any("collaborators/helper-bot" in " ".join(c) for c in forge.writes())


def test_apply_org_grants_an_active_agent_write_so_every_check_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, forge = fresh(tmp_path)
    ready(meta)
    forge.base_permission = "read"

    _, lines = apply(meta, forge, capsys)

    granted = [cmd[4] for cmd in forge.writes() if "permission=push" in cmd]
    assert len(granted) == 6, granted
    result = lines[lines.index("result:") + 1 :]
    assert not any("it needs write" in line for line in result)
    assert "OK       o/lean check: OK helper-bot has write on o/lean" in result
