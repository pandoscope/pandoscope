"""
The credentials reconciler's repositories, and its managed apps' coverage (#96).

A repository-level copy silently shadows the org's value, so a copy that should
not exist is as much drift as one that is missing. Adding a repository to an app's
installation can be automated; installing the app on the org cannot.
"""

from __future__ import annotations

from pandoscope.org import syncgh
from pandoscope.org.member import ORG_FILE, SECRETS_DIR
from pandoscope.org.orgconf import Rule
from pandoscope.org.orgsecrets import newer, replace_text
from pandoscope.org.synccreds import Creds, org_scoped
from pandoscope.org.syncscope import Listed, lists


def converge_repos(creds: Creds) -> None:
    """
    Converge each covered repository's own copies; report the ones it must not carry.

    A listing that was not read leaves its kind unchecked: nothing is set or
    deleted over it.
    """
    for repo in creds.repos:
        creds.report.say(f"== repo: {repo.name} ({repo.visibility}) ==")
        variables = creds.repo_vars(repo.name)
        secrets = syncgh.read(
            creds.report,
            creds.ctx.run,
            f"{repo.name} secrets",
            f"repos/{creds.org}/{repo.name}/actions/secrets",
            "secrets",
        )
        names = (
            None
            if secrets is None
            else {item["name"]: item.get("updated_at") for item in secrets}
        )
        for rule in creds.rules:
            if not creds.needs_copy(repo, rule):
                continue
            if rule.kind == "var" and variables is not None:
                _repo_var(creds, repo, rule, variables)
            elif rule.kind == "secret" and names is not None:
                _repo_secret(creds, repo, rule, names)
        for name, value in (variables or {}).items():
            _var_elsewhere(creds, repo, name, value)
        for name in names or []:
            _secret_elsewhere(creds, repo, name)


def _repo_var(creds: Creds, repo: Listed, rule: Rule, held: dict[str, str]) -> None:
    """Converge ``repo``'s copy of a variable it needs."""
    want = creds.want.get(rule.name)
    if want is None:
        return
    have = held.get(rule.name, "")
    full = f"{creds.org}/{repo.name}"
    fix = syncgh.gh(
        creds.ctx.run, "variable", "set", rule.name, "--repo", full, "--body", want
    )
    if have == want:
        creds.report.ok(f"{repo.name} var {rule.name}")
    elif not have:
        creds.report.apply(f"{repo.name} var {rule.name}: missing", fix)
    else:
        text = f"{repo.name} var {rule.name}: repo has '{have}', config wants '{want}'"
        creds.report.apply(text, fix)


def _repo_secret(
    creds: Creds, repo: Listed, rule: Rule, names: dict[str, object]
) -> None:
    """
    Converge ``repo``'s copy of a secret it needs: set one that is missing.

    ``names`` are the secrets ``repo`` holds, with the forge's update time of each.
    One it holds is replaced when its file is newer (``orgsecrets.newer``),
    and else left as it is.
    """
    file = creds.secret_file(rule)
    full = f"{creds.org}/{repo.name}"
    if rule.name in names:
        if file is not None and newer(file, names[rule.name]):
            fix = syncgh.secret_set(creds.ctx.run, rule.name, file, "--repo", full)
            text = replace_text(file, done=not creds.report.dry_run)
            creds.report.apply(f"{repo.name} secret {rule.name}: {text}", fix)
            return
        creds.report.ok(
            f"{repo.name} secret {rule.name} exists"
            " (content unverifiable, left as it is)"
        )
        return
    if file is None:
        creds.report.manual(
            f"{repo.name} secret {rule.name}: missing, and no file in {SECRETS_DIR}/"
            " to set it from"
        )
        return
    fix = syncgh.secret_set(creds.ctx.run, rule.name, file, "--repo", full)
    creds.report.apply(f"{repo.name} secret {rule.name}: missing", fix)


def _var_elsewhere(creds: Creds, repo: Listed, name: str, value: str) -> None:
    """Report or delete a variable ``repo`` carries that it should not."""
    report = creds.report
    rule = creds.declared(name)
    if rule is None:
        report.drifted(
            f"{repo.name} var {name}: not declared in {ORG_FILE} (value '{value}')"
            f" — declare it (e.g. scope 'only:{repo.name}') or delete it"
        )
        return
    if creds.needs_copy(repo, rule):
        return
    full = f"{creds.org}/{repo.name}"
    delete = syncgh.gh(creds.ctx.run, "variable", "delete", name, "--repo", full)
    if not repo.private and org_scoped(rule) and not lists(rule.scope, repo.name):
        # A leftover copy of an app ID makes the repository mint as an app
        # the org no longer uses.
        if not creds.org_converged:
            report.drifted(
                f"{repo.name} var {name}: repo-level copy shadows the org value"
                " (deletion deferred until the org level converges — it may be"
                " the only working copy)"
            )
        else:
            text = f"{repo.name} var {name}: repo-level copy shadows the org value"
            report.apply(text, delete)
        return
    text = f"{repo.name} var {name}: outside the credential's scope '{rule.scope}'"
    report.apply(text, delete)


def _secret_elsewhere(creds: Creds, repo: Listed, name: str) -> None:
    """
    Report a secret ``repo`` carries that it should not; never delete it.

    A misplaced secret might hold a value someone relies on, and its content
    cannot be read: deleting it stays a person's call.
    """
    report = creds.report
    rule = creds.declared(name)
    if rule is None:
        report.drifted(
            f"{repo.name} secret {name}: not declared in {ORG_FILE}"
            f" — declare it (e.g. scope 'only:{repo.name}') or delete it"
        )
        return
    if creds.needs_copy(repo, rule):
        return
    if not creds.org_converged and org_scoped(rule):
        report.drifted(
            f"{repo.name} secret {name}: repo-level copy shadows the org secret"
            " (deletion deferred until the org level converges)"
        )
        return
    report.drifted(
        f"{repo.name} secret {name}: outside the credential's scope '{rule.scope}'"
        " (its content cannot be read: delete it by hand once nothing relies on it)"
    )


def converge_apps(creds: Creds) -> None:
    """
    Make every managed app cover every covered repository.

    An installation listing or repository list that was not read is UNREAD,
    never "installed nowhere".
    """
    report, run = creds.report, creds.ctx.run
    for app in creds.conf.apps:
        report.say(f"== app: {app} ==")
        installations = syncgh.read(
            report,
            run,
            "the org's app installations",
            f"orgs/{creds.org}/installations",
            "installations",
        )
        if installations is None:
            continue
        found = [item for item in installations if item.get("app_slug") == app]
        if not found:
            report.manual(f"app {app}: not installed on the org at all")
            continue
        installation = found[0]
        if installation.get("repository_selection") == "all":
            report.ok(f"app {app} installed on all repositories")
            continue
        path = f"user/installations/{installation['id']}/repositories"
        what = f"app {app}'s repositories"
        listed = syncgh.read(report, run, what, path, "repositories")
        if listed is None:
            continue
        names = {item["name"] for item in listed}
        for repo in creds.repos:
            if repo.name in names:
                report.ok(f"app {app} covers {repo.name}")
                continue
            report.apply(
                f"app {app}: not installed on {repo.name}",
                syncgh.api(run, "PUT", f"{path}/{repo.id}"),
            )
