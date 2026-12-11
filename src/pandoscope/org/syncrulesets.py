"""
The rulesets reconciler: each repository's rulesets as declared (#96).

GitHub Free has no org-level rulesets, so "require this everywhere" means
converging every repository. A declared ruleset is created where it is missing,
updated where its body differs, and deleted where its scope leaves the repository
out: its body is declared, so deleting a copy loses nothing that cannot be placed
again. A ruleset nobody declared is reported, never deleted: destroying
someone's hand-made rule stays a person's call.
On the free plan the forge refuses a private repository's rulesets: a NOTE,
not drift, and the repository joins the run the day the plan changes.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pandoscope.org import syncgh
from pandoscope.org.orgconf import OrgConf
from pandoscope.org.syncreport import Report, Result, Stop
from pandoscope.org.syncscope import Context, Listed, admits, covered

CONVERGED = "Converged: every repo's rulesets match the declared state."
# The words of the forge's refusal of a private repository's rulesets
# under GitHub Free; checks.py matches the same words.
PLAN_REFUSAL = "Upgrade to GitHub Pro"
# What the forge adds to a ruleset besides its body.
SERVER_FIELDS = (
    "id",
    "node_id",
    "source",
    "source_type",
    "created_at",
    "updated_at",
    "_links",
    "current_user_can_bypass",
)


def normalize(body: Mapping[str, Any]) -> dict[str, Any]:
    """
    Return ``body`` as it compares: server fields gone, rules sorted by type.

    The forge decorates a ruleset and returns its rules in its own order.
    """
    found = {key: value for key, value in body.items() if key not in SERVER_FIELDS}
    rules = found.get("rules") or []
    found["rules"] = sorted(rules, key=lambda rule: str(rule.get("type")))
    found["bypass_actors"] = found.get("bypass_actors") or []
    return found


def sync_rulesets(
    conf: OrgConf,
    ctx: Context,
    bodies: Mapping[str, dict[str, Any]],
    *,
    dry_run: bool,
) -> Result:
    """
    Converge every covered repository's rulesets on ``conf``'s ruleset rules.

    ``bodies`` holds each declared ruleset's body by its name.
    Exit codes as ``syncreport`` says.
    Raises KeyError for a declared ruleset without a body, before any read,
    and what ``ctx.run`` raises for a write.
    """
    report = Report(dry_run, gate=ctx.gate)
    declared = [rule for rule in conf.rules if rule.kind == "ruleset"]
    wanted = {rule.name: bodies[rule.name] for rule in declared}
    try:
        _, repos = covered(report, ctx, conf.org)
    except Stop as stop:
        return report.stopped(stop)
    for repo in repos:
        report.say(f"== repo: {repo.name} ==")
        index = _index(report, ctx, conf.org, repo)
        if index is None:
            continue
        base = f"repos/{conf.org}/{repo.name}/rulesets"
        for rule in declared:
            live = index.get(rule.name)
            body = wanted[rule.name]
            if not admits(rule.scope, repo.name):
                if live is not None:
                    report.apply(
                        f"{repo.name} ruleset '{rule.name}': outside the ruleset's"
                        f" scope '{rule.scope}'",
                        syncgh.api(ctx.run, "DELETE", f"{base}/{live}"),
                    )
                continue
            if live is None:
                report.apply(
                    f"{repo.name} ruleset '{rule.name}': missing",
                    syncgh.api_body(ctx.run, "POST", base, body),
                )
                continue
            what = f"{repo.name} ruleset '{rule.name}'"
            have = syncgh.read(report, ctx.run, what, f"{base}/{live}", pages=False)
            if have is None:
                continue
            if normalize(have) == normalize(body):
                report.ok(what)
            else:
                report.apply(
                    f"{what}: differs from the canonical body",
                    syncgh.api_body(ctx.run, "PUT", f"{base}/{live}", body),
                )
        for name in index:
            if name not in wanted:
                report.drifted(
                    f"{repo.name} ruleset '{name}': not declared in the config,"
                    " which places no ruleset by that name: delete it on the forge"
                )
    return report.result(CONVERGED)


def _index(
    report: Report, ctx: Context, org: str, repo: Listed
) -> dict[str, int] | None:
    """
    Return ``repo``'s live rulesets, their ids by name; None when not read.

    The listing omits the bodies, so each is read by its id.
    A private repository the plan holds no rulesets on is a NOTE;
    any other refusal is UNREAD, on a private repository as on a public one.
    """
    path = f"repos/{org}/{repo.name}/rulesets"
    answer = syncgh.try_read(ctx.run, path)
    if answer.reason is None:
        return {item["name"]: item["id"] for item in answer.data}
    if repo.private and PLAN_REFUSAL in answer.reason:
        report.note(
            f"{repo.name}: rulesets are unavailable on private repos under the"
            " current GitHub plan — nothing to converge"
        )
    else:
        report.unreadable(f"{repo.name} rulesets ({path}): {answer.reason}")
    return None
