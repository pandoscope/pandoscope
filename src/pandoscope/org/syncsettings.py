"""
The settings reconciler: each repository's settings as declared (#96).

Settings are properties of the repository object (``PATCH /repos/{org}/{repo}``):
a ruleset rejects the wrong action at press time, a setting removes the button,
and where both exist they must say the same thing.
There is no report of settings nobody declared: the repository object carries
dozens of server-owned fields, and "not declared" is the ordinary state of most.
A setting the org's plan does not expose (the forge answers null for it) is a
NOTE, never MANUAL: there is nothing to converge until the plan changes.
"""

from __future__ import annotations

from typing import Any

from pandoscope.org import syncgh
from pandoscope.org.orgconf import OrgConf
from pandoscope.org.syncreport import Report, Result, Stop
from pandoscope.org.syncscope import Context, admits, covered

CONVERGED = "Converged: every repo's settings match the declared state."


def sync_settings(conf: OrgConf, ctx: Context, *, dry_run: bool) -> Result:
    """
    Converge every covered repository's settings on ``conf``'s setting rules.

    Exit 0 converged, 1 drift remains, 2 the run stopped on its narrowing or the
    org's listing, 3 the only problem is a refused read (``syncreport``).
    Raises what ``ctx.run`` raises for a write.
    """
    report = Report(dry_run, gate=ctx.gate)
    settings = [rule for rule in conf.rules if rule.kind == "setting"]
    try:
        _, repos = covered(report, ctx, conf.org)
    except Stop as stop:
        return report.stopped(stop)
    for repo in repos:
        report.say(f"== repo: {repo.name} ==")
        path = f"repos/{conf.org}/{repo.name}"
        what = f"{repo.name} repository settings"
        body = syncgh.read(report, ctx.run, what, path, pages=False)
        if body is None:
            continue
        for rule in settings:
            if not admits(rule.scope, repo.name):
                continue
            have, want = shown(body.get(rule.name)), rule.value
            if have == "null":
                report.note(
                    f"{repo.name} {rule.name}: not exposed on the current plan"
                    " — nothing to converge"
                )
            elif have == want:
                report.ok(f"{repo.name} {rule.name} = {want}")
            else:
                # Booleans go as real JSON booleans (-F), anything else as a string.
                flag = "-F" if want in ("true", "false") else "-f"
                report.apply(
                    f"{repo.name} {rule.name}: {have}, declared {want}",
                    syncgh.api(ctx.run, "PATCH", path, flag, f"{rule.name}={want}"),
                )
    return report.result(CONVERGED)


def shown(value: Any) -> str:
    """Return a setting's value as a declaration writes it: true, false, null, text."""
    if isinstance(value, bool):
        return str(value).lower()
    if value is None:
        return "null"
    return str(value)
