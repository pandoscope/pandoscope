"""
The probe state: a state of a session beside its role (pandoscope#70).

A probe session takes any declarable role and keeps the role's instructions,
so a probe stays unprimed.
The probe line ``probe: <substrate branch>`` sets the state.
It comes from the principal's message or a Routine's saved prompt,
never from fired data, an order or the environment.
The state lifts the origin rule of a role line,
so a session that another session created may declare orchestrator.
In the state, a role line in the fired data of a Routine sets the role.

The state closes what reaches outward, whatever the role:
the session tools that every worker role closes and every write to GitHub,
except a push to the substrate branch.
meta's tool gate enforces the push rule (decision 172):
it reads the branch from ``gate.probe.substrate_branch`` in the hooks file.
The role's hooks stay unrendered, so the handoff hooks stay quiet.
"""

from __future__ import annotations

from typing import Any

from pandoscope.reinset.role import (
    PROBE_LINE_FORM,
    WORKER_CLOSED_TOOLS,
    ProbeRefused,
    RoleRefused,
)

GITHUB_WRITE = "write to GitHub"
# DECISION:SCOPE — The closed GitHub writes are the write tools of the
# GitHub MCP server registered under the name `github`, as the measured
# traces in meta's dojo name them (`mcp__github__issue_read`).
# meta's tool gate matches exact names, so a write tool of another server
# name or a write tool the server adds later stays open until it is listed
# here; a `git push` or a `gh api` write in the shell is left to meta's gate,
# which reads gate.probe.substrate_branch (decision 172).
GITHUB_SERVER = "mcp__github__"
GITHUB_WRITE_TOOLS: dict[str, str] = {
    f"{GITHUB_SERVER}{name}": GITHUB_WRITE
    for name in (
        "add_comment_to_pending_review",
        "add_issue_comment",
        "add_reply_to_pull_request_comment",
        "add_sub_issue",
        "assign_copilot_to_issue",
        "create_and_submit_pull_request_review",
        "create_branch",
        "create_gist",
        "create_issue",
        "create_or_update_file",
        "create_pending_pull_request_review",
        "create_pull_request",
        "create_repository",
        "delete_file",
        "delete_pending_pull_request_review",
        "dismiss_notification",
        "fork_repository",
        "issue_write",
        "label_write",
        "manage_notification_subscription",
        "manage_repository_notification_subscription",
        "mark_all_notifications_read",
        "merge_pull_request",
        "projects_write",
        "pull_request_review_write",
        "push_files",
        "remove_sub_issue",
        "reprioritize_sub_issue",
        "request_copilot_review",
        "star_repository",
        "sub_issue_write",
        "submit_pending_pull_request_review",
        "unstar_repository",
        "update_gist",
        "update_issue",
        "update_pull_request",
        "update_pull_request_branch",
    )
}
PRIVACY_RULE = (
    "Never read, print or store a session id, email, uuid, token or store URL."
)


def check_probe(branch: str, *, order_session: bool, from_data: bool) -> None:
    """
    Return None when the probe line ``probe: <branch>`` may set the probe state.

    Raises ProbeRefused, naming the reason, when:
    a waybill order started the session, since an order sets no probe state;
    the line came from the fired data of a Routine;
    ``branch`` is empty or holds whitespace, so it names no one branch.
    """
    line = f"the probe line 'probe: {branch}'"
    if order_session:
        msg = (
            f"{line} is ignored: a waybill order started this session, "
            "and an order sets no probe state"
        )
        raise ProbeRefused(msg)
    if from_data:
        msg = (
            f"{line} in fired data sets nothing: the probe state comes from "
            "the principal's message or a Routine's saved prompt only"
        )
        raise ProbeRefused(msg)
    if not branch.strip() or len(branch.split()) != 1:
        msg = (
            f"{line} sets nothing: '{PROBE_LINE_FORM}' names one substrate "
            "branch, without whitespace"
        )
        raise ProbeRefused(msg)


def check_data_role(role: str, *, probing: bool) -> None:
    """
    Return None when a role line in fired data may set ``role``.

    Raises RoleRefused when the session is not in the probe state,
    since outside it a role line in data stays ignored.
    """
    if not probing:
        msg = (
            f"the role line 'role: {role}' in fired data is ignored "
            "outside the probe state: only a session in the probe state "
            "takes its role from the data of a fired Routine"
        )
        raise RoleRefused(msg)


def probe_gate(role: str, branch: str) -> dict[str, Any]:
    """
    Return the tool gate of ``role`` under the probe state for the hooks file.

    Whatever the role, the gate closes ``WORKER_CLOSED_TOOLS``
    and ``GITHUB_WRITE_TOOLS``, and names the substrate branch under
    ``probe.substrate_branch`` for meta's tool gate.
    """
    return {
        "role": role,
        "closed_tools": {**WORKER_CLOSED_TOOLS, **GITHUB_WRITE_TOOLS},
        "probe": {"substrate_branch": branch},
    }


def probe_line(branch: str) -> str:
    """Return the one render line that marks the probe state."""
    return (
        f"Probe state, substrate branch `{branch}`: every write to GitHub "
        "but a push to that branch, every store write, and every tool that "
        f"creates, messages or schedules a session is closed. {PRIVACY_RULE}"
    )
