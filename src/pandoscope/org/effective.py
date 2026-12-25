"""
The last screen of ``init repo``: what the repository would get (#77, finding 6).

From the org's config as it stands, with the new entry:
member of which org and the config commit; one line per setting, variable,
secret name, protection rule, collaborator rule and app, each with the rule
it comes from; what siblings of the same kind get that this one does not;
the template, its ref, the commit it resolves to and every stamp answer;
the agent's access and what grants it; each secret file as present or missing;
the person's steps and the notes; and the exact ``apply`` command, last.
"""

from __future__ import annotations

import base64
import json
from typing import Any

import yaml
from jinja2 import StrictUndefined, TemplateError
from jinja2.sandbox import SandboxedEnvironment

from pandoscope.org import forge
from pandoscope.org.checks import PUSH
from pandoscope.org.forge import Run
from pandoscope.org.member import ORG_FILE, SECRETS_DIR, Member, config_commit
from pandoscope.org.orgconf import OrgConf, Rule, rules_for
from pandoscope.org.ownreconcile import (
    collaborator_rule,
    undeclared_traits,
)
from pandoscope.org.plan import Repo
from pandoscope.org.reconcilers import member_conf
from pandoscope.org.seed import resolve_template_ref
from pandoscope.org.snapshotbranch import KEYWORDS, TICKET
from pandoscope.stamp import TEMPLATE_URL

LABELS = {
    "setting": "setting",
    "var": "variable",
    "secret": "secret",
    "ruleset": "protection rule",
}
TEMPLATE_SLUG = TEMPLATE_URL.removeprefix("https://github.com/")


class _Tolerant(yaml.SafeLoader):
    """A safe loader that reads an unknown tag (copier's ``!include``) as None."""


_Tolerant.add_multi_constructor("!", lambda loader, suffix, node: None)


def screen(
    member: Member,
    *,
    run: Run,
    git: Run,
    sources: dict[str, str] | None = None,
) -> list[str]:
    """
    Return the last screen's lines for ``member``, its last line the apply command.

    After the first line, the entry itself: its name, kind, purpose, visibility,
    direct_pushes and a stamped entry's template ref,
    each with where ``sources`` says it came from
    (a flag, asked, derived from the forge); "the entry" where it names none.
    Reads the forge, never writes it: the template's ref and questions,
    and the agent's membership of the org where readable.
    Raises what ``run`` raises for anything but a refused read.
    """
    conf = member_conf(member)
    commit = config_commit(member.meta, git)
    repo, full = member.repo, member.full
    lines = [
        f"{full}: member of {member.org}; config {commit.sha} of {member.meta},"
        f" with the entry in {ORG_FILE} not committed yet"
    ]
    lines += _entry(repo, sources or {})
    rules = rules_for(conf, repo.name)
    lines += [_rule_line(rule, member) for rule in rules]
    lines += _collaborators(conf, repo)
    lines += [
        f"app {app}: the repository joins its installation"
        " (a managed app of the credentials reconciler)"
        for app in conf.apps
    ]
    lines += _siblings(conf, member)
    lines += _template(repo, run)
    lines.append(_agent(member, run))
    lines += _steps(conf, member)
    lines.append(f"pandoscope apply repo {repo.name} --meta {member.meta}")
    return lines


def _entry(repo: Repo, sources: dict[str, str]) -> list[str]:
    """The entry's own fields, each with where it came from (second-round finding 6)."""
    fields = [
        ("name", repo.name),
        ("kind", kind_of(repo)),
        *(
            [("store", repo.answers["agentic_subtemplate"])]
            if kind_of(repo) == "store"
            else []
        ),
        ("purpose", repo.purpose),
        ("visibility", "private" if repo.private else "public"),
    ]
    lines = [
        f"entry {key}: {value} ({sources.get(key, 'the entry')})"
        for key, value in fields
    ]
    pushes = str(repo.direct_pushes).lower()
    source = sources.get("direct_pushes", "the default; init does not ask it")
    lines.append(f"entry direct_pushes: {pushes} ({source})")
    if repo.stamped:
        given = "the entry" if repo.template_ref else "the default"
        source = sources.get("template_ref", given)
        lines.append(f"entry template_ref: {repo.stamp_ref} ({source})")
    return lines


def kind_of(repo: Repo) -> str:
    """Return the entry kind ``repo`` was read from: code, docs, store or plain."""
    if not repo.stamped:
        return "plain"
    if repo.answers.get("agentic_subtemplate") != "template":
        return "store"
    return repo.answers["agentic_project_kind"]


def _rule_line(rule: Rule, member: Member) -> str:
    source = f'({rule.conf}: "{rule.entry}")'
    label = LABELS[rule.kind]
    if rule.kind == "secret":
        path = member.meta / SECRETS_DIR / rule.value
        # DECISION:SEC — existence only: the wizard never reads secret material.
        found = "present" if path.exists() else "missing"
        return f"{label} {rule.name} from {path}: {found} {source}"
    if rule.kind == "ruleset":
        return f"{label} {rule.name} {source}"
    return f"{label} {rule.name} = {rule.value} {source}"


def _collaborators(conf: OrgConf, repo: Repo) -> list[str]:
    return [f"collaborator rule: {collaborator_rule(conf, repo)}"]


def _siblings(conf: OrgConf, member: Member) -> list[str]:
    kind = kind_of(member.repo)
    own = {rule.entry for rule in rules_for(conf, member.repo.name)}
    siblings = [
        repo
        for repo in member.plan
        if repo.name != member.repo.name and kind_of(repo) == kind
    ]
    lines = []
    for sibling in siblings:
        lines += [
            f"sibling {sibling.name} of kind {kind} gets {LABELS[rule.kind]}"
            f' {rule.name} ({rule.conf}: "{rule.entry}");'
            f" {member.repo.name} is outside that scope"
            for rule in rules_for(conf, sibling.name)
            if rule.entry not in own
        ]
    if not lines:
        names = ", ".join(sibling.name for sibling in siblings) or "none"
        lines.append(
            f"siblings of kind {kind} ({names}) get nothing {member.repo.name} does not"
        )
    return lines


def _template(repo: Repo, run: Run) -> list[str]:
    if not repo.stamped:
        return ["template: none; a plain entry is created with the forge's README"]
    ref = repo.stamp_ref
    commit = resolve_template_ref(ref, run)
    lines = [f"template at {ref}, commit {commit} ({TEMPLATE_URL})"]
    lines += [
        f"answer {key} = {value} (the entry)"
        for key, value in sorted(repo.answers.items())
    ]
    known: dict[str, Any] = dict(repo.answers)
    for key, question in _questions(run, commit).items():
        if key in repo.answers:
            continue
        if not (isinstance(question, dict) and "default" in question):
            lines.append(f"answer {key}: the template gives no default")
            continue
        value = _render(question["default"], known)
        if value is None:
            lines.append(
                f"answer {key}: the template's default, computed at stamp time"
            )
            continue
        known[key] = value
        lines.append(f"answer {key} = {value} (the template's default)")
    return lines


def _render(default: Any, known: dict[str, Any]) -> Any:
    """
    Return ``default`` rendered with the answers ``known`` so far, as copier would.

    A default that is not a string is its own value.
    Returns None when the default needs what only the stamp has:
    an answer not known yet, or a function of the template's Jinja extensions.
    """
    if not isinstance(default, str):
        return default
    # DECISION:FALLBACK — missing: the template's Jinja extensions (copier
    # loads them at stamp time) and answers the stamp alone computes. In their
    # place the line says the default is computed at stamp time, never its
    # source (finding 0 of the trial of #86); the screen itself tells the
    # owner. Test (test_wizard.py):
    # test_a_templated_default_is_rendered_or_said_to_be_computed_at_stamp_time.
    environment = SandboxedEnvironment(undefined=StrictUndefined)
    try:
        return environment.from_string(default).render(known)
    except TemplateError:
        return None


def _questions(run: Run, commit: str) -> dict[str, Any]:
    """Return the questions of the template's ``copier.yml`` at ``commit``."""
    out = run(
        ["gh", "api", f"repos/{TEMPLATE_SLUG}/contents/copier.yml?ref={commit}"], None
    )
    text = base64.b64decode(json.loads(out)["content"]).decode()
    data = yaml.load(text, Loader=_Tolerant)  # noqa: S506 - a SafeLoader subclass
    return {
        key: value
        for key, value in (data or {}).items()
        if not key.startswith("_") and value is not None
    }


def _agent(member: Member, run: Run) -> str:
    """Say what grants the agent write on the repository after the run."""
    agent, org, full = member.agent, member.org, member.full
    membership = _read(run, f"orgs/{org}/memberships/{agent}")
    if membership is None:
        return (
            f"agent {agent}: not a member of {org} as {forge.caller(run)} sees it;"
            f" the check after apply will report MISSING until it has write on {full}"
        )
    found = _read(run, f"orgs/{org}") or {}
    base = found.get("default_repository_permission")
    role = membership.get("role")
    if base is None:
        return (
            f"agent {agent}: {role} of {org}; the org's base permission is not"
            f" readable here, so the check after apply verifies write on {full}"
        )
    if base in PUSH:
        return (
            f"agent {agent}: {role} of {org}; the org's base permission {base}"
            f" grants it write on {full}"
        )
    return (
        f"agent {agent}: {role} of {org}; the org's base permission {base} is less"
        f" than write: grant write on {full}, or the check after apply reports MISSING"
    )


def _read(run: Run, path: str) -> dict[str, Any] | None:
    """Return the JSON the forge answers for ``path``; None when refused or absent."""
    try:
        found: dict[str, Any] = json.loads(run(["gh", "api", path], None))
    except RuntimeError as error:
        if "HTTP 403" in str(error) or "HTTP 404" in str(error):
            return None
        raise
    return found


def _steps(conf: OrgConf, member: Member) -> list[str]:
    repo = member.repo
    lines = []
    if repo.private and any(
        rule.kind == "ruleset" for rule in rules_for(conf, repo.name)
    ):
        lines.append(
            "NOTE on a private repository under GitHub Free the forge holds"
            " no rulesets: the protection rules above are then"
            " a limit of the plan, not placed"
        )
    lines += undeclared_traits(conf, repo)
    # Ruling 2 of #75 (2026-11-30): apply runs from the config pull request's
    # branch, and the pull request merges after it. Ruling 10 of #96 (#113),
    # approve last: an approver approves the head that holds the snapshot.
    approvers = ", ".join(member.approvers)
    lines += [
        *_pull_request_step(member),
        "owner's step: then run, from that branch at the owner's terminal,"
        " and approve its plan; after it, have an approver"
        f" ({approvers}) approve the pull request with the snapshot, and merge it:",
    ]
    return lines


def _pull_request_step(member: Member) -> list[str]:
    """
    Return the lines of the owner's step that opens the config pull request (#160).

    Where the config repository holds ``KEYWORDS``, the step names that file's
    branch pattern and reference keywords: the repository's ticket gate holds
    the pull request to both.
    Without the file, a NOTE says why the step names neither, and the step
    follows it.
    Raises what reading ``KEYWORDS`` raises.
    """
    keywords = member.meta / KEYWORDS
    if not keywords.exists():
        # DECISION:FALLBACK — missing: the config repository's ticket-gate
        # keywords. In their place the step names no keyword and no branch
        # pattern, as snapshotbranch.py then holds a branch to no pattern.
        # The NOTE line tells the session. Test (test_wizard.py):
        # test_without_the_keywords_file_the_owners_step_names_none_and_says_why.
        return [
            f"NOTE {member.meta} holds no {KEYWORDS}: the owner's step names no"
            " reference keyword and no branch pattern",
            f"owner's step: commit {ORG_FILE} on a branch,"
            f" open a pull request to {member.org}'s config repository,"
            " and wait for its checks",
        ]
    rules = json.loads(keywords.read_text())
    *others, last = rules["allowed"]
    named = f"{', '.join(others)} or {last}" if others else last
    # DECISION:SCOPE — the branch pattern is named as the file holds it, not
    # filled in to a branch name as snapshotbranch.py fills one in: the owner
    # names this branch, and the pattern holds for every config repository.
    return [
        f"owner's step: commit {ORG_FILE} on a branch that matches the"
        f" branch_pattern {rules['branch_pattern']}, open a pull request to"
        f" {member.org}'s config repository whose body references its ticket"
        f" with {named} #{TICKET} ({KEYWORDS}), and wait for its checks"
    ]
