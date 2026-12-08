"""
The org's agent: a member of the org first, then a writer on every repository (#96).

The second real run of ``apply org`` showed both gaps: the agent had been
invited to the org and could do nothing until it accepted with its own
account, and no step granted it write, so every repository's check said
MISSING. ``status org`` and ``apply org`` read the agent's membership
(``state``), ``apply org`` invites an agent that is not invited, and an
invitation not accepted yet is the agent's step, said once for the org with
the command to run. The repositories' write follows the membership: the
collaborators reconciler grants it once the agent is an active member
(``synccollab``), and a repository's check reads a missing write before then
as waiting on the membership (``checks``).
"""

from __future__ import annotations

import json

from pandoscope.org.forge import Run
from pandoscope.org.records import Record

# The agent's step on an invitation to the org, run as the agent.
ACCEPT = "gh api -X PATCH user/memberships/orgs/{org} -f state=active"
# The agent's step on an invitation to a repository, run as the agent.
ACCEPT_REPO = "gh api -X PATCH user/repository_invitations/{id}"
# What a repository's check says while the agent's membership is not active;
# ``orgfold`` folds it to one line for the org, as it folds the plan's limits.
WAITS = "the agent's write waits on its membership of {org}"
ACTIVE = "active"
PENDING = "pending"


def membership_state(org: str, agent: str, run: Run) -> str | None:
    """
    Return the state of ``agent``'s membership of ``org``: active or pending.

    None when the forge knows no membership (404): the agent is not invited.
    Raises what ``run`` raises for any other refusal.
    """
    path = f"orgs/{org}/memberships/{agent}"
    try:
        out = run(["gh", "api", path, "--jq", ".state"], None)
    except RuntimeError as error:
        if "HTTP 404" in str(error):
            return None
        raise
    return out.strip()


def membership(org: str, agent: str, state: str | None) -> Record:
    """
    Return the org-level record of ``agent``'s membership of ``org`` in ``state``.

    Not invited is a CHANGE, which ``apply org`` makes (``invite``); pending is
    MANUAL, naming the command the agent runs to accept; active is OK.
    """
    what = f"{org} agent"
    if state is None:
        text = (
            f"would invite {agent} as a member of {org};"
            f" {agent} then accepts the invitation"
        )
        return Record(what, "CHANGE", text, ACTIVE, "not invited")
    if state == PENDING:
        return Record(what, "MANUAL", pending_text(org, agent), ACTIVE, PENDING)
    if state == ACTIVE:
        return Record(what, "OK", f"{agent} is a member of {org}", ACTIVE, ACTIVE)
    text = f"{agent}'s membership of {org} is {state}, not active"
    return Record(what, "MANUAL", text, ACTIVE, state)


def pending_text(org: str, agent: str) -> str:
    """Say that ``agent`` has not accepted its invitation, and how it does."""
    return (
        f"{agent} is invited to {org} and has not accepted: a person's step,"
        f" run as {agent}: `{ACCEPT.format(org=org)}`;"
        f" its write on {org}'s repositories follows"
    )


def invite(org: str, agent: str, run: Run) -> list[Record]:
    """
    Invite ``agent`` as a member of ``org``; return what the forge then shows.

    The invitation is read back: DONE, then the agent's step while it is
    pending; DRIFT when the forge shows no membership after the write.
    Raises what ``run`` raises.
    """
    path = f"orgs/{org}/memberships/{agent}"
    run(["gh", "api", "-X", "PUT", path, "-f", "role=member"], None)
    state = membership_state(org, agent, run)
    what = f"{org} agent"
    if state is None:
        text = f"invited {agent} to {org}, and the forge shows no membership after it"
        return [Record(what, "DRIFT", text, ACTIVE, "not invited")]
    done = Record(what, "DONE", f"invited {agent} as a member of {org}", ACTIVE, state)
    if state == ACTIVE:
        return [done]
    return [done, membership(org, agent, state)]


def repo_invitation(full: str, agent: str, run: Run) -> int | None:
    """
    Return the id of ``agent``'s pending invitation to ``full``; None without one.

    Raises what ``run`` raises.
    """
    cmd = ["gh", "api", f"repos/{full}/invitations", "--paginate", "--slurp"]
    out = run(cmd, None)
    pages = json.loads(out) if out.strip() else []
    for item in (item for page in pages for item in page):
        if (item.get("invitee") or {}).get("login") == agent:
            return int(item["id"])
    return None
