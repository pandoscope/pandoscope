"""
The collaborators reconciler: a ceiling on direct collaborators' roles (#96).

GitHub Free enforces no rulesets on private repositories, so the merge button
works on red there. Repository permissions are the control the plan still
honours: on each private repository that carries the merge bot's switch
variable, every direct collaborator is held at the managed role, so the merge
bot, which merges only once ci-ok is green, is the one path to main.
The bot-merge workflow checks the same two facts before it merges, so people
lose write exactly where the bot gains it. Org owners keep admin on every
repository, whatever any reconciler does: they are named, never changed.
"""

from __future__ import annotations

from pandoscope.org import syncgh
from pandoscope.org.orgconf import OrgConf
from pandoscope.org.syncreport import Report, Result, Stop
from pandoscope.org.syncscope import Context, Listed, covered, refused

REMAINS = "Drift remains. See the DRIFT and MANUAL lines above."


def sync_collaborators(conf: OrgConf, ctx: Context, *, dry_run: bool) -> Result:
    """
    Hold every non-owner direct collaborator at ``conf.managed_role`` where switched.

    A repository is switched when it is private and its variable ``conf.switch``
    is ``true``; a refused read of its variables is UNREAD, never "not switched".
    Exit codes as ``syncreport`` says; 2 also when the org's owners cannot be read.
    Raises what ``ctx.run`` raises for a write.
    """
    report = Report(dry_run)
    role = str(conf.managed_role)
    converged = f"Converged: every switched repo holds its non-owners at {role}."
    try:
        _, repos = covered(report, ctx, conf.org)
        owners = _owners(ctx, conf.org)
    except Stop as stop:
        return report.stopped(stop)
    for repo in repos:
        switched = _switched(report, ctx, conf, repo)
        if switched is None:
            continue
        if not switched:
            report.ok(f"{repo.name}: not switched, collaborators left alone")
            continue
        report.say(f"== repo: {repo.name} ==")
        path = f"repos/{conf.org}/{repo.name}/collaborators?affiliation=direct"
        found = syncgh.read(report, ctx.run, f"{repo.name} collaborators", path)
        for item in found or []:
            login, held = item["login"], item.get("role_name")
            if login in owners:
                report.note(
                    f"{repo.name} {login}: org owner keeps admin. The bot is a"
                    " convenience for owners and a rule for everyone else"
                )
            elif held == role:
                report.ok(f"{repo.name} {login} = {role}")
            else:
                report.apply(
                    f"{repo.name} {login}: {held}, declared {role}",
                    syncgh.api(
                        ctx.run,
                        "PUT",
                        f"repos/{conf.org}/{repo.name}/collaborators/{login}",
                        "-f",
                        f"permission={role}",
                    ),
                )
    return report.result(converged, REMAINS)


def _owners(ctx: Context, org: str) -> set[str]:
    """The org's owners; raises Stop when they cannot be read."""
    path = f"orgs/{org}/members?role=admin"
    answer = syncgh.try_read(ctx.run, path)
    if answer.reason is not None:
        raise refused(path, "the org's owners")
    return {item["login"] for item in answer.data}


def _switched(report: Report, ctx: Context, conf: OrgConf, repo: Listed) -> bool | None:
    """Whether ``repo`` is switched; None after an UNREAD line for its variables."""
    if not repo.private or conf.switch is None:
        return False
    found = syncgh.read(
        report,
        ctx.run,
        f"{repo.name} actions variables",
        f"repos/{conf.org}/{repo.name}/actions/variables",
        "variables",
    )
    if found is None:
        return None
    return any(
        item["name"] == conf.switch and item["value"] == "true" for item in found
    )
