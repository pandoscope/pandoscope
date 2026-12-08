"""
``init org``: the first org file of an org, in a new local directory.

It writes ``org.yml`` (the org section and the default repo plan) and lays out
the secrets directory with one empty file per secret the org section names.
It writes nothing on the forge; ``apply org`` creates what the file declares.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pandoscope.org import blockyaml, secretsdir
from pandoscope.org.forge import Run, org_repos
from pandoscope.org.member import ORG_FILE, SECRETS_DIR
from pandoscope.org.orgsection import (
    FORGE_PLANS,
    KEY_FILE,
    MERGE_BOT,
    PROTECTION_TEXT,
    PROTECTIONS,
    RULESETS,
    SECTION_KEY,
    OrgSection,
    default_section,
    section_data,
)
from pandoscope.org.plan import Repo, default_plan
from pandoscope.org.planfile import entry_data, read_plan
from pandoscope.org.signer import AGENT_GITCONFIG
from pandoscope.org.wizard import Ask
from pandoscope.stamp import TEMPLATE_REF

HEADER = (
    "# The org's config: what it holds above its repositories (org_settings),\n"
    "# and one entry per repository. Written by `pandoscope init org`;\n"
    "# change it in a config pull request.\n"
)
GITIGNORE = ".secrets/\n"


@dataclass(frozen=True)
class OrgGiven:
    """What the caller answered with flags; None (or empty) asks for it."""

    project: str | None = None
    description: str | None = None
    approvers: list[str] = field(default_factory=list)
    agent: str | None = None
    forge_plan: str | None = None
    protection: str | None = None
    bot_name: str | None = None
    board_url: str | None = None
    signing_key: str | None = None


@dataclass(frozen=True)
class OrgDraft:
    """
    The first org file, not written yet: its text, section and plan.

    ``signing_key`` is the path of the agent's public SSH signing key that
    ``AGENT_GITCONFIG`` will name; None where that file exists already.
    """

    org: str
    text: str
    section: OrgSection
    plan: list[Repo]
    agent: str = ""
    signing_key: str | None = None


def unanswered(given: OrgGiven, meta: Path) -> list[str]:
    """
    Return the flags whose absence would make ``init org`` ask; empty when none.

    ``--agent-signing-key`` is asked only where ``meta`` holds no
    ``AGENT_GITCONFIG`` yet.
    """
    wanted = {
        "--project": given.project,
        "--description": given.description,
        "--approver": given.approvers,
        "--agent": given.agent,
        "--forge-plan": given.forge_plan,
        "--protection": given.protection,
    }
    if not (meta / AGENT_GITCONFIG).exists():
        wanted["--agent-signing-key"] = given.signing_key
    return [flag for flag, value in wanted.items() if not value]


def signing_key_path(given: str) -> str:
    """
    Return the agent's signing key path as ``AGENT_GITCONFIG`` names it.

    A path under ``~`` stays so; any other is made absolute, since git reads
    the file from the stamp's directory (``signer.signing_config``).
    Raises ValueError for an empty path or one with a line break.
    """
    path = given.strip()
    if not path or "\n" in path or "\r" in path:
        msg = f"--agent-signing-key {given!r} refused: name the public key's path"
        raise ValueError(msg)
    if path.startswith("~"):
        return path
    return str(Path(path).absolute())


def agent_gitconfig(key: str) -> str:
    """Return the agent's git config file: SSH signing with the key at ``key``."""
    quoted = key.replace("\\", "\\\\").replace('"', '\\"')
    return f'[gpg]\n\tformat = ssh\n[user]\n\tsigningkey = "{quoted}"\n'


def check_meta(meta: Path) -> None:
    """
    Refuse a ``--meta`` that is no new directory, or whose path the secrets cannot take.

    It must not exist, or be an empty directory.
    Its path is walked as the secrets directory's will be (``secretsdir.walk``):
    a symlink the user may change is refused, naming the resolved path to pass instead.
    Raises ValueError naming what to do.
    """
    if (meta / ORG_FILE).exists():
        msg = (
            f"--meta {meta} holds {ORG_FILE} already:"
            f" `pandoscope status org --meta {meta}` reads it"
        )
        raise ValueError(msg)
    if meta.exists() and (not meta.is_dir() or any(meta.iterdir())):
        msg = (
            f"--meta {meta} is not a new directory: init org writes the first"
            " config of an org into an empty or new one"
        )
        raise ValueError(msg)
    existing = meta.absolute()
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    try:
        os.close(secretsdir.walk(existing, create=False))
    except ValueError as error:
        msg = (
            f"--meta {meta} refused: {error};"
            f" pass the resolved path instead: --meta {os.path.realpath(meta)}"
        )
        raise ValueError(msg) from error


def draft_org(
    org: str,
    given: OrgGiven,
    *,
    run: Run,
    ask: Ask,
    plan_read: str | None,
    meta: Path,
) -> OrgDraft:
    """
    Return the first org file of ``org`` from ``given``, asking what it leaves open.

    The repo plan is the default one (``plan.default_plan``), each stamped entry
    at the default template ref. ``plan_read`` is the plan the forge names,
    offered as the answer to the plan's question. The agent's signing key is
    asked where ``meta`` holds no ``AGENT_GITCONFIG`` yet, and left out where it does.
    Raises ValueError, before any question, for a repository of the org's live
    listing the default plan lacks, and for answers the org file refuses.
    """
    project = given.project or ask("name of the project's code repository: ").strip()
    plan = [
        _at_default_ref(repo)
        for repo in default_plan(
            org,
            project=project,
            description=given.description or ask(f"purpose of {project}: ").strip(),
            approvers=given.approvers or _ask_logins(ask),
        )
    ]
    planned = {repo.name.lower() for repo in plan}
    extra = [name for name in org_repos(org, run) if name.lower() not in planned]
    if extra:
        msg = (
            f"{org} holds repositories the default plan lacks: {extra};"
            " init org writes the first config of an org without them"
        )
        raise ValueError(msg)
    agent = given.agent or ask("agent login the org's sessions act as: ").strip()
    signing_key = None
    if not (meta / AGENT_GITCONFIG).exists():
        signing_key = signing_key_path(
            given.signing_key
            or ask(f"path of {agent}'s public SSH signing key (its .pub): ")
        )
    forge_plan = given.forge_plan or _ask_plan(ask, plan_read)
    protection = given.protection or _ask_protection(ask, forge_plan)
    section = default_section(
        org,
        plan,
        forge_plan=forge_plan,
        protection=protection,
        bot_name=given.bot_name or default_bot_name(org),
        board_url=given.board_url,
    )
    data: dict[str, Any] = {
        "org": org,
        "agent": agent,
        "approvers": list(given.approvers) or _approvers(plan),
        SECTION_KEY: section_data(section),
        "repos": [entry_data(repo) for repo in plan],
    }
    text = HEADER + blockyaml.dump(data)
    return OrgDraft(org, text, section, plan, agent, signing_key)


def check_draft(draft: OrgDraft, scratch: Path) -> None:
    """Refuse a draft the org file's reader refuses; raises its ValueError."""
    path = scratch / ORG_FILE
    path.write_text(draft.text)
    read_plan(path, draft.org)


def secret_files(meta: Path, section: OrgSection) -> list[tuple[Path, str]]:
    """Return each secret's file in ``meta``'s secrets directory, with its purpose."""
    secrets = meta / SECRETS_DIR
    return [(secrets / item.file, item.purpose) for item in section.secrets]


def screen(meta: Path, draft: OrgDraft) -> list[str]:
    """Return the confirmation screen: the org file, then the secret files."""
    lines = [f"{meta / ORG_FILE} would hold:", ""]
    lines += [f"  {line}" for line in draft.text.splitlines()]
    lines += ["", f"{meta / SECRETS_DIR} would hold one empty file per secret:"]
    for path, purpose in secret_files(meta, draft.section):
        lines.append(f"  {path}: {purpose}")
    bot = draft.section.release_bot.name
    lines.append(
        f"the release bot's key goes to {meta / SECRETS_DIR / KEY_FILE}"
        f" when apply creates the GitHub App {bot}"
    )
    config = meta / AGENT_GITCONFIG
    if draft.signing_key is None:
        lines.append(f"{config} names the agent's signing key already: left as it is")
    else:
        lines.append(
            f"{config} would name {draft.agent}'s signing key {draft.signing_key}"
            " (gpg.format ssh): the agent signs the stamps and the config commits"
        )
    lines.append(f"protection of main: {PROTECTION_TEXT[draft.section.protection]}")
    lines.append("nothing is written on the forge")
    return lines


def write_org(meta: Path, draft: OrgDraft) -> list[tuple[Path, str]]:
    """
    Write the org file and lay out the secrets directory; return each secret file.

    ``meta`` is created; the secrets directory is created private (0700),
    each secret file empty and private (0600), never over an existing entry;
    ``AGENT_GITCONFIG`` private (0600) where the draft names a signing key;
    ``.gitignore`` keeps the secrets directory out of git.
    Raises ValueError as ``secretsdir.walk`` and ``check_private`` do.
    """
    meta.mkdir(parents=True, exist_ok=True)
    secrets = meta / SECRETS_DIR
    fd = secretsdir.walk(secrets, create=True)
    try:
        secretsdir.check_private(fd, secrets)
        files = secret_files(meta, draft.section)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
        for path, _ in files:
            os.close(os.open(path.name, flags, 0o600, dir_fd=fd))
        if draft.signing_key is not None:
            name = Path(AGENT_GITCONFIG).name
            config = os.open(name, flags, 0o600, dir_fd=fd)
            with os.fdopen(config, "w") as written:
                written.write(agent_gitconfig(draft.signing_key))
    finally:
        os.close(fd)
    (meta / ".gitignore").write_text(GITIGNORE)
    (meta / ORG_FILE).write_text(draft.text)
    return files


def forge_plan_of(org: str, run: Run) -> str | None:
    """Return the plan the forge names for ``org``; None where it names none."""
    found = json.loads(run(["gh", "api", f"orgs/{org}"], None))
    name = (found.get("plan") or {}).get("name")
    return str(name) if name else None


def default_bot_name(org: str) -> str:
    """Return ``<org>-release-bot``, shortened to fit an app name's 34 characters."""
    suffix = "-release-bot"
    return org[: 34 - len(suffix)].rstrip("-") + suffix


def _at_default_ref(repo: Repo) -> Repo:
    """Return ``repo`` naming the default template ref, when it is stamped."""
    if not repo.stamped:
        return repo
    return Repo(
        repo.name,
        repo.purpose,
        repo.answers,
        private=repo.private,
        direct_pushes=repo.direct_pushes,
        template_ref=TEMPLATE_REF,
    )


def _approvers(plan: list[Repo]) -> list[str]:
    """The approvers the plan's merge gate names."""
    for repo in plan:
        named = repo.answers.get("agentic_merge_approvers")
        if named:
            return named.split(",")
    return []


def _ask_logins(ask: Ask) -> list[str]:
    answer = ask("approvers (comma-separated logins): ")
    return [login.strip() for login in answer.split(",") if login.strip()]


def _ask_plan(ask: Ask, plan_read: str | None) -> str:
    offered = f" [{plan_read}]" if plan_read else ""
    answer = ask(f"the org's forge plan ({', '.join(FORGE_PLANS)}){offered}: ").strip()
    return answer or plan_read or ""


def _ask_protection(ask: Ask, forge_plan: str) -> str:
    offered = MERGE_BOT if forge_plan == "free" else RULESETS
    print("how main is protected:")
    for name in PROTECTIONS:
        print(f"  {name}: {PROTECTION_TEXT[name]}")
    answer = ask(f"protection ({', '.join(PROTECTIONS)}) [{offered}]: ").strip()
    return answer or offered
