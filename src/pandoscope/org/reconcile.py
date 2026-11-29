"""
Seed an org's repos by running meta's reconcilers against it.

Each reconciler is a ``scripts/sync-gh-*.sh`` in a meta checkout.
It reads its conf from a ``SYNC_*_CONF`` env var
and its org from that conf's ``ORG=`` line
(interface authority: each script's header comment).
Exit 0 means converged, 1 means DRIFT or MANUAL lines remain,
anything else is a usage or conf error.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pandoscope.org.confs import (
    Credentials,
    credentials_conf,
    retarget,
    retarget_excepts,
    with_setting,
)
from pandoscope.org.plan import Repo

Exec = Callable[[list[str], dict[str, str]], tuple[int, str]]
REPORTED = ("DRIFT", "MANUAL", "FIXED")
# meta's scripts/lib/scope.sh declares with this top-level line that every
# reconciler narrows its repos to SYNC_REPOS (pandoscope/meta#212).
CONTRACT = "SYNC_REPOS_CONTRACT=1"
CONTRACT_LINE = re.compile(rf"^{CONTRACT}$", re.MULTILINE)


@dataclass(frozen=True)
class Outcome:
    """
    What one reconciler did.

    ``code`` is its exit status, None when it was skipped.
    ``lines`` are its DRIFT, MANUAL and FIXED lines, or the reason it was skipped.
    """

    name: str
    code: int | None
    lines: list[str]


def run_script(cmd: list[str], env: dict[str, str]) -> tuple[int, str]:
    """Run ``cmd`` with ``env`` over the process environment; return code and output."""
    done = subprocess.run(  # noqa: S603 - commands are built here, not from input
        cmd,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr


def require_seeded(org: str, secrets: Path) -> None:
    """
    Refuse a ``secrets`` directory that org init has not made.

    Org init seeds the directory it finds missing, laying out the placeholders
    for the secret material; a run that made the directory instead
    would leave it unseeded for good.
    Raises ValueError when ``secrets`` does not exist,
    asking for the directory that holds the org's secret material.
    """
    if not secrets.exists():
        msg = (
            f"secrets dir {secrets} does not exist for org={org!r}:"
            " pass the directory that holds this org's secret material with --secrets;"
            " the run writes its generated confs there."
            " Only `pandoscope org init` makes a fresh one, for a new org,"
            " because it seeds a directory it finds missing"
        )
        raise ValueError(msg)


def require_narrowing(meta: Path) -> None:
    """
    Refuse a meta checkout that does not declare the ``SYNC_REPOS`` contract.

    The contract is the top-level line ``SYNC_REPOS_CONTRACT=1``
    in ``scripts/lib/scope.sh``:
    meta declares with it that every reconciler narrows its repos to ``SYNC_REPOS``.
    Mirrored pair: meta's ``scripts/lib/scope.sh`` is the authority on the line.
    Raises ValueError naming the contract.
    """
    # DECISION:SEC — a reconciler that ignores SYNC_REPOS reconciles the whole org,
    # and the rulesets sync deletes managed rulesets on every repo it reads as
    # out of scope; so a checkout that does not declare the contract is refused
    # before anything runs. A name found in the scripts is no proof (a comment,
    # or a commit of meta#212 whose narrowed runs are not yet correct).
    scope = meta / "scripts" / "lib" / "scope.sh"
    if scope.exists() and CONTRACT_LINE.search(scope.read_text()):
        return
    found = "does not declare it" if scope.exists() else "is missing"
    msg = (
        f"meta checkout {meta} cannot narrow a reconcile with SYNC_REPOS,"
        f" so it would reconcile the whole org: {scope} {found};"
        f" the reconcilers honour SYNC_REPOS from the meta that declares {CONTRACT}"
        " there (pandoscope/meta#212)"
    )
    raise ValueError(msg)


def reconcile(
    org: str,
    plan: list[Repo],
    meta: Path,
    secrets: Path,
    creds: Credentials | None,
    *,
    dry_run: bool,
    exec_: Exec = run_script,
    only: str | None = None,
) -> list[Outcome]:
    """
    Run meta's reconcilers against ``org`` in dependency order.

    Settings and rulesets first;
    then credentials, which place the BOT_MERGE_ENABLED switch;
    then collaborators, which read it.
    The settings conf also declares main as every planned repo's default branch,
    so a repo created before the run ends up on the stamp's branch.
    Generated confs and every script's state live under ``secrets``,
    the org's gitignored secrets directory.
    A fresh ``secrets`` directory is seeded first,
    which lays out the placeholder files for the secret material.
    ``creds`` None skips credentials: the release-bot app does not exist yet.
    ``only`` narrows the run to that one planned repo
    with ``SYNC_REPOS=only:<name>`` in every script's environment;
    the confs still come from the whole ``plan``.
    A narrowed run never seeds, and it needs a ``secrets`` directory
    that an org-wide run has made.
    Returns one outcome per reconciler.
    Raises RuntimeError naming the script and its output
    on an exit other than 0 or 1,
    and ValueError when a meta conf cannot be retargeted,
    when ``only`` is no planned repo,
    when ``meta`` cannot narrow a run (``require_narrowing``),
    or when a narrowed run finds no ``secrets`` directory.
    """
    scripts = meta / "scripts"
    confs = secrets / "confs"
    narrowed = {} if only is None else narrowing(org, plan, meta, secrets, only)
    seed_credentials = only is None and not secrets.exists()
    confs.mkdir(parents=True, exist_ok=True)
    direct = [repo.name for repo in plan if repo.direct_pushes]
    planned = f"only:{','.join(repo.name for repo in plan)}"

    def conf(name: str, text: str) -> str:
        path = confs / name
        path.write_text(text)
        return str(path)

    def meta_conf(name: str) -> str:
        return retarget((scripts / name).read_text(), org)

    def call(name: str, script: str, env: dict[str, str], *flags: str) -> Outcome:
        cmd = ["bash", str(scripts / script), *flags]
        code, out = exec_(cmd, {**env, **narrowed})
        if code not in (0, 1):
            msg = f"{script} for org={org!r} failed (exit {code}): {out.strip()}"
            raise RuntimeError(msg)
        lines = [line for line in out.splitlines() if line.startswith(REPORTED)]
        return Outcome(name, code, lines)

    mode = ["--dry-run"] if dry_run else []
    outcomes = [
        call(
            "settings",
            "sync-gh-repo-settings.sh",
            {
                "SYNC_SETTINGS_CONF": conf(
                    "repo-settings.conf",
                    with_setting(
                        meta_conf("repo-settings.conf"),
                        "default_branch",
                        "main",
                        planned,
                    ),
                ),
                "SYNC_SETTINGS_STATE_DIR": str(secrets / "state" / "repo-settings"),
            },
            *mode,
        ),
        call(
            "rulesets",
            "sync-gh-repo-rulesets.sh",
            {
                "SYNC_RULESETS_CONF": conf(
                    "repo-rulesets.conf",
                    retarget_excepts(meta_conf("repo-rulesets.conf"), direct),
                ),
                "SYNC_RULESETS_STATE_DIR": str(secrets / "state" / "rulesets"),
            },
            *mode,
        ),
    ]
    if creds is None:
        outcomes.append(
            Outcome(
                "credentials",
                None,
                [
                    "skipped: no release-bot app given, so no Actions variables,"
                    " secrets or merge-bot switch are placed; pass --release-bot-app"
                    " and --release-bot-client-id with the org's release-bot GitHub App"
                    " (created first if the org has none)"
                ],
            )
        )
    else:
        env = {
            "SYNC_CREDENTIALS_CONF": conf(
                "actions-credentials.conf", credentials_conf(org, plan, creds)
            ),
            "SYNC_CREDENTIALS_SECRETS_DIR": str(secrets),
        }
        if seed_credentials:
            call("credentials-seed", "sync-gh-actions-credentials.sh", env, "--seed")
        outcomes.append(
            call("credentials", "sync-gh-actions-credentials.sh", env, *mode)
        )
    outcomes.append(
        call(
            "collaborators",
            "sync-gh-repo-collaborators.sh",
            {
                "SYNC_COLLABORATORS_CONF": conf(
                    "repo-collaborators.conf", meta_conf("repo-collaborators.conf")
                )
            },
            *mode,
        )
    )
    return outcomes


def narrowing(
    org: str, plan: list[Repo], meta: Path, secrets: Path, only: str
) -> dict[str, str]:
    """
    Return the environment that narrows a run of ``org``'s reconcilers to ``only``.

    It has no side effect,
    so a caller runs it before its own to refuse a run that cannot be narrowed.
    Raises ValueError when ``only`` is no repo of ``plan``,
    when ``meta`` cannot narrow a run (``require_narrowing``),
    or when ``secrets`` does not exist (``require_seeded``).
    """
    names = [repo.name for repo in plan]
    if only not in names:
        msg = (
            f"cannot narrow the reconcile of org={org!r} to repo={only!r}:"
            f" the plan holds {names}"
        )
        raise ValueError(msg)
    require_narrowing(meta)
    # DECISION:SCOPE — a narrowed run never seeds (meta skips the seed under
    # SYNC_REPOS), and making the directory here would read as seeded to org init.
    require_seeded(org, secrets)
    return {"SYNC_REPOS": f"only:{only}"}
