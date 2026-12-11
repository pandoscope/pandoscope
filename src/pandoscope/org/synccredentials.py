"""
The credentials reconciler's entry: its phases in order (#96).

What it converges and why: ``synccreds``. The org level first
(``synccredorg``), then each repository and the managed apps' coverage
(``synccredrepos``).
"""

from __future__ import annotations

from pandoscope.org.orgconf import OrgConf
from pandoscope.org.synccredorg import converge_org, read_org_vars, resolve_wanted
from pandoscope.org.synccredrepos import converge_apps, converge_repos
from pandoscope.org.synccreds import Creds
from pandoscope.org.syncreport import Report, Result, Stop
from pandoscope.org.syncscope import Context, covered

CONVERGED = "Converged: everything checked is in the desired state."


def sync_credentials(conf: OrgConf, ctx: Context, *, dry_run: bool) -> Result:
    """
    Converge the org's credentials on ``conf``'s variables, secrets and apps.

    A narrowed run reads the org's variables for the values its repositories
    take from there, and writes and reports nothing at org level but the
    managed app's coverage of its own repositories.
    Exit codes as ``syncreport`` says.
    Raises what ``ctx.run`` raises for a write.
    """
    report = Report(dry_run, gate=ctx.gate)
    creds = Creds(conf, ctx, report)
    try:
        listing, creds.repos = covered(report, ctx, conf.org)
    except Stop as stop:
        return report.stopped(stop)
    creds.public = [repo.name for repo in listing if not repo.private]
    if creds.narrowed:
        read_org_vars(creds)
        resolve_wanted(creds)
    else:
        converge_org(creds)
    converge_repos(creds)
    converge_apps(creds)
    return report.result(CONVERGED)
