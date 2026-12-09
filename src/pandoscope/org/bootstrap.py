"""
``apply org``'s bootstrap: an org's first run, from ``init org``'s directory.

Ruling 1 of #96: while the org has no config repository on the forge that holds
``org.yml``, ``apply org`` runs from that directory, which is no git checkout.
It is approved at the terminal only, with no pull-request checks.
It creates ``meta`` first and stamps it as the agent, signed; then it commits
``org.yml`` and the ``.gitignore`` line that keeps the secrets directory out of
git into meta as the agent's signed commit, and pushes it; at the end the first
snapshots follow the same way.
The secrets directory is never committed. Every later run goes through the
config pull request, from a clone of meta.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import yaml

from pandoscope.org import forge
from pandoscope.org.forge import Run
from pandoscope.org.member import ORG_FILE, SECRETS_DIR
from pandoscope.org.plan import Repo
from pandoscope.org.seed import GH_CREDENTIAL, commit_as
from pandoscope.org.signer import Signer

CONFIG = "meta"
CONFIG_MESSAGE = (
    "chore(org): the org's first config\n\n"
    "org.yml as `pandoscope init org` wrote it, committed by the bootstrap"
    " of `pandoscope apply org`.\n"
)
IGNORED = f"{SECRETS_DIR}/"


def require_bootstrap(
    org: str, plan: list[Repo], meta: Path, run: Run, *, login: str
) -> None:
    """
    Refuse a bootstrap from ``meta`` when the org's config is already on the forge.

    The plan must name the config repository ``meta``; the forge's ``meta``,
    when it exists, must not hold ``org.yml`` on its default branch yet
    (a run that stopped after creating it goes on from where it stopped).
    Raises ValueError naming what to do instead, the clone as ``login`` makes
    it (``clone_command``), and what ``run`` raises.
    """
    if not any(repo.name == CONFIG for repo in plan):
        msg = (
            f"{meta / ORG_FILE} names no repository {CONFIG}: the bootstrap creates"
            f" the org's config repository {CONFIG} first; add its entry"
        )
        raise ValueError(msg)
    if not holds_config(org, run):
        return
    clone = Path(f"{meta}-clone")
    msg = (
        f"{org}/{CONFIG} holds {ORG_FILE} already, so {meta} is no bootstrap:"
        f" clone it, `{clone_command(org, login, clone)}`,"
        f" move {meta / SECRETS_DIR} into the clone (`mv {meta / SECRETS_DIR}"
        f" {clone}/`), and run apply org from the clone's branch of a config"
        " pull request"
    )
    raise ValueError(msg)


def holds_config(org: str, run: Run) -> bool:
    """
    Return whether ``org``'s config repository on the forge holds ``org.yml``.

    Raises what ``run`` raises for any answer but "not found".
    """
    if not forge.repo_present(org, CONFIG, run):
        return False
    try:
        run(["gh", "api", f"repos/{org}/{CONFIG}/contents/{ORG_FILE}"], None)
    except RuntimeError as error:
        if "HTTP 404" in str(error):
            return False
        raise
    return True


def bootstrapped_from(meta: Path) -> tuple[str, Path] | None:
    """
    Return the org and the bootstrap's directory whose clone ``meta`` is meant to be.

    The bootstrap's last line names the clone ``<init dir>-clone``
    (``orgsnaps._next``): a ``meta`` of that name, beside an ``init org``
    directory whose ``org.yml`` names its org, is that clone, made or not.
    None for any other ``meta``.
    """
    if not meta.name.endswith("-clone"):
        return None
    source = meta.with_name(meta.name.removesuffix("-clone"))
    try:
        data = yaml.safe_load((source / ORG_FILE).read_text())
    except (OSError, yaml.YAMLError):
        return None
    org = data.get("org") if isinstance(data, dict) else None
    return (org, source) if isinstance(org, str) else None


def clone_instead(meta: Path, org: str, source: Path, login: str) -> str:
    """
    Say that ``org``'s config is on the forge already, and how to clone it.

    ``source`` is the bootstrap's directory, which holds the secrets
    directory to move into the clone.
    """
    commands = clone_command(org, login, meta)
    if (source / SECRETS_DIR).is_dir() and not (meta / SECRETS_DIR).exists():
        commands += f" && mv {source / SECRETS_DIR} {meta}/"
    aside = ""
    if meta.exists() and any(meta.iterdir()):
        aside = (
            f" {meta} is not empty, so git clones nothing into it: move it aside first;"
        )
    return (
        f"{meta} holds no {ORG_FILE} and is no git checkout, but {org}/{CONFIG}"
        f" holds {ORG_FILE}: the bootstrap is done, and the config lives there;"
        f"{aside} clone it as {login}, `{commands}`, then run the command again"
    )


def url_of(org: str) -> str:
    """Return the config repository's HTTPS URL."""
    return f"https://github.com/{org}/{CONFIG}.git"


def clone_command(org: str, login: str, directory: Path | str) -> str:
    """
    Return the command that clones ``org``'s config repository as ``login``.

    Over HTTPS with ``login``'s token from gh, whichever account gh has active
    and whatever credential helper git has: the agent account, which gh may
    have active, has no access to a new org's repositories until it is a
    member with write (the third real run of #96).
    """
    helpers = " ".join(GH_CREDENTIAL[:3]) + f" '{GH_CREDENTIAL[3]}'"
    return (
        f"GH_TOKEN=$(gh auth token --user {login}) git {helpers}"
        f" clone {url_of(org)} {directory}"
    )


def commit_into(
    org: str,
    meta: Path,
    paths: list[str],
    checkout: Path,
    *,
    signer: Signer,
    message: str,
    run: Run,
) -> None:
    """
    Commit ``paths`` of ``meta`` into the config repository as ``signer``; push it.

    ``checkout`` is a clone of the config repository: the stamp's directory of
    this run, or, where it is missing, a new clone. Each path, a file or a
    directory, is copied from ``meta``; the ``.gitignore`` keeps its lines and
    gains the secrets directory's (``IGNORED``). Nothing under the secrets
    directory is ever copied.
    Raises ValueError for a path under the secrets directory, and what
    ``run`` and ``seed.commit_as`` raise; nothing is pushed unless the commit
    is ``signer``'s, signed.
    """
    if not checkout.exists():
        run(["git", *GH_CREDENTIAL, "clone", url_of(org), str(checkout)], None)
        checkout.mkdir(parents=True, exist_ok=True)
    for path in paths:
        if path == SECRETS_DIR or path.startswith(IGNORED):
            msg = f"{path} is under the secrets directory, which is never committed"
            raise ValueError(msg)
        source, target = meta / path, checkout / path
        if path == ".gitignore":
            _ignore_secrets(target)
        elif source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    push_commit(org, checkout, paths, signer=signer, message=message, run=run)


def push_commit(
    org: str,
    checkout: Path,
    paths: list[str],
    *,
    signer: Signer,
    message: str,
    run: Run,
) -> None:
    """
    Commit ``paths`` of ``checkout`` as ``signer``, signed, and push it to ``main``.

    ``checkout`` is a clone of the config repository on ``main``: the stamp's
    directory, or, when a run from ``main`` finishes the bootstrap, the
    owner's clone itself, so that it holds the commit it pushed.
    Raises what ``run`` and ``seed.commit_as`` raise; nothing is pushed unless
    the commit is ``signer``'s, signed.
    """
    run(["git", "add", "--", *paths], checkout)
    commit_as(checkout, signer, message, run)
    run(["git", *GH_CREDENTIAL, "push", url_of(org), "HEAD:main"], checkout)


def _ignore_secrets(gitignore: Path) -> None:
    """Make ``gitignore`` keep the secrets directory out of git, its lines kept."""
    lines = gitignore.read_text().splitlines() if gitignore.exists() else []
    if IGNORED not in lines and f"/{IGNORED}" not in lines:
        lines.append(IGNORED)
    gitignore.write_text("".join(f"{line}\n" for line in lines))


def config_paths(written: list[str]) -> list[str]:
    """Return what meta's first config commit holds: org file, ignore, ``written``."""
    return [ORG_FILE, ".gitignore", *written]
