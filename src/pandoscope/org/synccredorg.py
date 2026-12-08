"""
The credentials reconciler's org level: the org's own copies, and each value (#96).

An unread listing must never read as an empty one: that would set every
credential over values nobody saw. So a refused read leaves its kind unchecked.
"""

from __future__ import annotations

from collections.abc import Callable

from pandoscope.org import syncgh
from pandoscope.org.member import ORG_FILE, SECRETS_DIR
from pandoscope.org.orgconf import Rule
from pandoscope.org.orgsecrets import newer, replace_text
from pandoscope.org.synccreds import ADOPT, Creds, org_scoped
from pandoscope.org.syncscope import kind, listed


def read_org_vars(creds: Creds) -> None:
    """Read the org's variables and their visibility; a refused read reads none."""
    found = syncgh.read(
        creds.report,
        creds.ctx.run,
        "the org's variables",
        f"orgs/{creds.org}/actions/variables",
        "variables",
    )
    creds.org_vars_read = found is not None
    for item in found or []:
        creds.org_has[item["name"]] = str(item["value"])
        creds.org_vis[item["name"]] = str(item.get("visibility") or "all")


def resolve_wanted(creds: Creds) -> None:
    """
    Resolve the value every declared variable must have, into ``creds.want``.

    A narrowed run resolves only what its repositories carry: a variable none of
    them carries must not turn its run MANUAL. An ``@adopt`` value no readable
    place holds is MANUAL; one an unread place may hold is left unresolved,
    so nothing is set from a guess.
    """
    for rule in creds.rules:
        if rule.kind != "var":
            continue
        if creds.narrowed and not creds.admitted_need(rule):
            continue
        want = rule.value
        if want == ADOPT:
            adopted = _adopted(creds, rule)
            if adopted is None:
                continue
            if not adopted:
                creds.report.manual(
                    f"var {rule.name}: value is @adopt but no current value exists"
                    " anywhere in its scope — set it once by hand"
                )
                continue
            want = adopted
        creds.want[rule.name] = want


def _adopted(creds: Creds, rule: Rule) -> str | None:
    """The value an ``@adopt`` variable has now; "" for none, None when unread."""
    if org_scoped(rule):
        if not creds.org_vars_read:
            return None
        return creds.org_has.get(rule.name, "")
    for repo in listed(rule.scope):
        held = creds.repo_vars(repo)
        if held is None:
            return None
        if held.get(rule.name):
            return held[rule.name]
    return ""


def converge_org(creds: Creds) -> None:
    """
    Converge the org-level copy of every declared credential; judge the org level.

    The org level is known good when nothing DRIFT, MANUAL or UNREAD was reported
    so far: only then may a public repository's shadowing copy be deleted
    (``synccredrepos``), since until then it may be what keeps releases working.
    """
    report, org = creds.report, creds.org
    report.say(f"== org: {org} ==")
    read_org_vars(creds)
    secrets = syncgh.read(
        report,
        creds.ctx.run,
        "the org's secrets",
        f"orgs/{org}/actions/secrets",
        "secrets",
    )
    secret_vis = {
        item["name"]: str(item.get("visibility") or "all") for item in secrets or []
    }
    secret_at = {item["name"]: item.get("updated_at") for item in secrets or []}
    resolve_wanted(creds)
    if creds.org_vars_read:
        for rule in creds.rules:
            if rule.kind == "var" and org_scoped(rule) and rule.name in creds.want:
                _org_var(creds, rule)
        for name, value in creds.org_has.items():
            _extra(creds, "var", name, f" (value '{value}')")
    if secrets is not None:
        for rule in creds.rules:
            if rule.kind == "secret" and org_scoped(rule):
                held = secret_vis.get(rule.name), secret_at.get(rule.name)
                _org_secret(creds, rule, *held)
        for name in secret_vis:
            _extra(creds, "secret", name, "")
    creds.org_converged = report.drift == 0 and report.unread == 0


def _visibility(creds: Creds, rule: Rule) -> tuple[str, list[str], list[str]]:
    """The visibility ``rule``'s scope needs, its selection, and the flags to set it."""
    if kind(rule.scope) == "except":
        selection = creds.selection(rule)
        flags = ["--visibility", "selected", "--repos", ",".join(selection)]
        return "selected", selection, flags
    return "all", [], ["--visibility", "all"]


def _selected(creds: Creds, noun: str, name: str) -> list[str] | None:
    """The repositories an org credential is selected for; None after UNREAD."""
    kind_path = "variables" if noun == "var" else "secrets"
    found = syncgh.read(
        creds.report,
        creds.ctx.run,
        f"org {noun} {name}'s selected repositories",
        f"orgs/{creds.org}/actions/{kind_path}/{name}/repositories",
        "repositories",
    )
    return None if found is None else sorted(item["name"] for item in found)


def _org_var(creds: Creds, rule: Rule) -> None:
    """Converge one org-scoped variable: its value, visibility and selection."""
    report, name = creds.report, rule.name
    want, have = creds.want[name], creds.org_has.get(name, "")
    wantvis, selection, flags = _visibility(creds, rule)
    havevis = creds.org_vis.get(name, "")
    cmd = ["variable", "set", name, "--org", creds.org, "--body", want, *flags]
    fix = syncgh.gh(creds.ctx.run, *cmd)
    if not have:
        report.apply(f"org var {name}: missing", fix)
    elif have != want:
        # Variables are not secret: naming both values makes "differs" a diagnosis.
        report.apply(f"org var {name}: org has '{have}', config wants '{want}'", fix)
    elif havevis != wantvis:
        text = f"org var {name}: visibility is '{havevis}', scope needs '{wantvis}'"
        report.apply(text, fix)
    elif wantvis == "selected":
        _selection(creds, "var", name, selection, fix)
    else:
        report.ok(f"org var {name}")


def _selection(
    creds: Creds,
    noun: str,
    name: str,
    selection: list[str],
    fix: Callable[[], object],
) -> None:
    """Converge the selection of an ``except:`` credential; an unread one is UNREAD."""
    selected = _selected(creds, noun, name)
    if selected is None:
        return
    if selected != sorted(selection):
        text = (
            f"org {noun} {name}: selected repos differ from the except-scope selection"
        )
        creds.report.apply(text, fix)
    elif noun == "var":
        creds.report.ok(f"org var {name}")
    else:
        creds.report.ok(_secret_ok(name, "content unverifiable, left as it is"))


def _org_secret(
    creds: Creds, rule: Rule, havevis: str | None, updated_at: object
) -> None:
    """
    Converge one org-scoped secret from its file.

    One that exists is replaced when its file is newer than the forge's copy,
    updated at ``updated_at`` (``orgsecrets.newer``), and else left alone.
    """
    report, name = creds.report, rule.name
    wantvis, selection, flags = _visibility(creds, rule)
    file = creds.secret_file(rule)
    if file is None:
        if havevis is None:
            report.manual(
                f"org secret {name}: missing, and no file in {SECRETS_DIR}/"
                " to set it from"
            )
        elif havevis != wantvis:
            # Changing a secret's visibility re-uploads its material.
            report.manual(
                f"org secret {name}: visibility is '{havevis}', scope needs"
                f" '{wantvis}' — needs the material in {SECRETS_DIR}/ to re-set"
            )
        else:
            report.ok(_secret_ok(name, "no local file to compare"))
        return
    fix = syncgh.secret_set(creds.ctx.run, name, file, "--org", creds.org, *flags)
    if havevis is None:
        report.apply(f"org secret {name}: missing", fix)
    elif havevis != wantvis:
        text = f"org secret {name}: visibility is '{havevis}', scope needs '{wantvis}'"
        report.apply(text, fix)
    elif newer(file, updated_at):
        text = replace_text(file, done=not report.dry_run)
        report.apply(f"org secret {name}: {text}", fix)
    elif wantvis == "selected":
        _selection(creds, "secret", name, selection, fix)
    else:
        report.ok(_secret_ok(name, "content unverifiable, left as it is"))


def _secret_ok(name: str, why: str) -> str:
    return f"org secret {name} exists ({why})"


def _extra(creds: Creds, noun: str, name: str, value: str) -> None:
    """Report an org copy nothing declares, or one an ``only:`` scope rules out."""
    rule = creds.declared(name)
    if rule is None:
        creds.report.drifted(
            f"org {noun} {name}: not declared in {ORG_FILE}{value}"
            " — declare it or delete it"
        )
    elif not org_scoped(rule):
        creds.report.drifted(
            f"org {noun} {name}: declared '{rule.scope}' but set at org level{value}"
            " — delete the org copy"
        )
