"""
The check step: one line per point, starting OK, MISSING, MANUAL or NOTE (#71, #77).

A MISSING line fails the run; a MANUAL line names what only someone else can do;
a NOTE line names a limit nobody can change.
"""

from __future__ import annotations

import json

from pandoscope.org.forge import Run
from pandoscope.org.orgagent import (
    ACCEPT_REPO,
    ACTIVE,
    WAITS,
    membership_state,
    repo_invitation,
)
from pandoscope.org.plan import Repo
from pandoscope.org.reposync import StepReport

# The rulesets the reconcilers place; a repo that takes direct pushes
# carries only the first, as their `except:` scopes say.
RULESETS = ("verified-signatures", "protect-main", "require-ci-ok")
DIRECT_PUSH_RULESETS = ("verified-signatures",)
PUSH = ("write", "maintain", "admin")
# What the forge answers for rulesets on a private repo under a plan without them.
PLAN_REFUSAL = "Upgrade to GitHub Pro"
# The name the org object gives that plan.
FREE_PLAN = "free"
# The settings that plan does not apply on a private repository, with what each
# gives: the forge accepts the change and keeps the old value
# (finding 2 of the trial of #86; the config repository's ticket meta#215).
PLAN_SETTINGS = {"allow_auto_merge": "auto-merge"}


def requirements(
    owner: str, repo: Repo, agent: str | None, *, rulesets: bool = True
) -> list[str]:
    """
    Return what ``check_repo`` will require of ``owner/repo``, from the entry alone.

    One line per point, in the check's order; no forge call.
    ``rulesets`` False leaves out the rulesets: the plan holds none
    (``plan_limits`` says so).
    """
    full = f"{owner}/{repo.name}"
    wanted = DIRECT_PUSH_RULESETS if repo.direct_pushes else RULESETS
    return [
        f"{full} is {'private' if repo.private else 'public'}",
        f"{full}'s default branch is main",
        *(f"{full} has ruleset {name}" for name in wanted if rulesets),
        f"{agent} can push to {full} ({', '.join(PUSH[:-1])} or {PUSH[-1]})"
        if agent
        else f"an agent named in the file (agent: <login>) that can push to {full}",
    ]


def holds_rulesets(owner: str, repo: Repo, run: Run) -> bool:
    """
    Return whether ``owner``'s plan holds rulesets on ``repo``.

    Only a private repository under the free plan holds none.
    A plan the caller may not read (the org object names it to owners only)
    may hold them, so it counts as holding them.
    """
    if not repo.private:
        return True
    try:
        found = json.loads(run(["gh", "api", f"orgs/{owner}"], None))
    except RuntimeError:
        # DECISION:FALLBACK — the org object cannot be read, or names no plan
        # (it names it to owners only; see the return below), so the plan is unknown.
        # What runs instead: the rulesets stay points to check, as on a plan that
        # holds them. The session is told by those "will check: ... has ruleset"
        # lines, and after the run by the check's NOTE when the plan holds none.
        # Test: test_status.py, test_rulesets_are_still_a_point_to_check_where_
        # the_plan_may_hold_them.
        return True
    return (found.get("plan") or {}).get("name") != FREE_PLAN


def plan_limits(owner: str, repo: Repo) -> list[str]:
    """
    Return the NOTEs that the rulesets of ``owner/repo`` are a limit of the plan.

    For a private repository under the free plan, whose rulesets
    ``requirements`` leaves out; then the NOTEs of ``setting_limits``.
    """
    full = f"{owner}/{repo.name}"
    wanted = DIRECT_PUSH_RULESETS if repo.direct_pushes else RULESETS
    return [
        f"NOTE {full}: rulesets {', '.join(wanted)} are not placed:"
        f" {owner}'s plan ({FREE_PLAN}) holds no rulesets on a private repository;"
        " a limit of the plan, not a requirement that fails",
        *setting_limits(full),
    ]


def setting_limits(full: str) -> list[str]:
    """
    Return one NOTE per setting of ``PLAN_SETTINGS`` that ``full`` does not get.

    For a private repository under the free plan.
    """
    return [
        f"NOTE {full}: {key} is not applied: {setting_limit(full, key)}"
        for key in PLAN_SETTINGS
    ]


def setting_limit(full: str, key: str) -> str:
    """Say why the free plan does not apply ``key`` of ``PLAN_SETTINGS`` on ``full``."""
    owner = full.split("/")[0]
    return (
        f"{owner}'s plan holds no {PLAN_SETTINGS[key]} on a private repository;"
        " a limit of the plan"
    )


def plan_settings(owner: str, repo: Repo, run: Run) -> list[str]:
    """
    Return the settings ``owner``'s plan does not apply on ``repo``.

    Those of ``PLAN_SETTINGS`` where the plan holds no rulesets either
    (``holds_rulesets``, the same plan check); none elsewhere.
    Raises what ``holds_rulesets`` raises.
    """
    return [] if holds_rulesets(owner, repo, run) else list(PLAN_SETTINGS)


def check_repo(owner: str, repo: Repo, agent: str | None, run: Run) -> StepReport:
    """
    Check ``owner/repo`` against its entry and report it as the "check" step.

    The points: the visibility the entry declares, main as the default branch,
    the rulesets meta places, and push access for ``agent``.
    The step's state is MISSING when any line is, else MANUAL when any line is, else OK.
    Raises what ``run`` raises, except the plan's refusal of rulesets,
    which is a NOTE line: a limit of the plan that nobody can change (#77),
    followed by a NOTE for each setting of ``PLAN_SETTINGS``, which the same
    plan does not apply.
    """
    full = f"{owner}/{repo.name}"
    lines: list[str] = []
    meta = run(
        ["gh", "api", f"repos/{full}", "--jq", '"\\(.visibility) \\(.default_branch)"'],
        None,
    )
    visibility, branch = meta.split()
    want = "private" if repo.private else "public"
    lines.append(
        _line(visibility == want, f"{full} is {visibility}", f"the entry says {want}")
    )
    lines.append(
        _line(
            branch == "main",
            f"{full}'s default branch is {branch}",
            "it should be main",
        )
    )
    lines.extend(_rulesets(full, repo, run))
    if agent is None:
        lines.append(f"MISSING {full}: no agent named; add agent: <login> to the file")
    else:
        lines.append(_agent_line(owner, full, agent, run))
    for state in ("MISSING", "MANUAL"):
        if any(line.startswith(state) for line in lines):
            return StepReport("check", state, lines)
    return StepReport("check", "OK", lines)


def _agent_line(owner: str, full: str, agent: str, run: Run) -> str:
    """
    Say whether ``agent`` can push to ``full``, and what it waits on where not.

    Write follows the agent's membership of ``owner``: while that is not active,
    a missing write is a NOTE that waits on it (``orgagent.WAITS``), said once
    for the org; an invitation to ``full`` not accepted yet is the agent's
    step, MANUAL; any other missing write is MISSING.
    Raises what ``run`` raises.
    """
    permission = run(
        [
            "gh",
            "api",
            f"repos/{full}/collaborators/{agent}/permission",
            "--jq",
            ".permission",
        ],
        None,
    ).strip()
    fact = f"{agent} has {permission} on {full}"
    if permission in PUSH:
        return f"OK {fact}"
    if membership_state(owner, agent, run) != ACTIVE:
        return f"NOTE {fact}: {WAITS.format(org=owner)}, which it has not accepted"
    invitation = repo_invitation(full, agent, run)
    if invitation is not None:
        accept = ACCEPT_REPO.format(id=invitation)
        return (
            f"MANUAL {fact}: it is invited with write and has not accepted:"
            f" a person's step, run as {agent}: `{accept}`"
        )
    return f"MISSING {fact}: it needs write"


def _rulesets(full: str, repo: Repo, run: Run) -> list[str]:
    try:
        out = run(["gh", "api", f"repos/{full}/rulesets", "--jq", ".[].name"], None)
    except RuntimeError as error:
        if PLAN_REFUSAL not in str(error):
            raise
        return [
            f"NOTE {full}: the forge's plan holds no rulesets on a private repo;"
            " the merge bot and the collaborator ceiling stand in for them",
            *setting_limits(full),
        ]
    present = set(out.split())
    wanted = DIRECT_PUSH_RULESETS if repo.direct_pushes else RULESETS
    return [
        _line(name in present, f"{full} has ruleset {name}", "it is not there")
        for name in wanted
    ]


def _line(ok: bool, fact: str, gap: str) -> str:
    return f"OK {fact}" if ok else f"MISSING {fact}: {gap}"
