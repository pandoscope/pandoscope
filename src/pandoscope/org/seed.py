"""Stamp a repo whose main has no commit, and push the stamp as main's first commit."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Protocol

import yaml

from pandoscope.org.forge import CommandNotFound, Run
from pandoscope.org.plan import Repo
from pandoscope.org.signer import Signer, require_signed
from pandoscope.stamp import TEMPLATE_URL, copier_version

ANSWERS_FILE = ".copier-answers.agentic.yml"
STAMP_MESSAGE = "chore: stamp agentic-engineering-template scaffold"
# What a second stamp is expected to match (finding 3 of the trial of #86).
REPRODUCIBLE = (
    "Reproducible: a second stamp of these inputs is expected to match this"
    " commit's tree and this message; its author, committer, dates and signature"
    " are this run's"
)
# The push takes gh's credential, whatever git protocol gh is set to (#53).
GH_CREDENTIAL = (
    "-c",
    "credential.helper=",
    "-c",
    "credential.helper=!gh auth git-credential",
)
FULL_HASH = re.compile(r"[0-9a-f]{40}")
# `git describe --tags --always` past a tag (`v5.0.2-3-g1b77b88`), or with no tag.
ABBREVIATED = re.compile(r"(?:-\d+-g|^)([0-9a-f]{7,40})$")


class StampRefused(RuntimeError):
    """The stamp fails its own hooks, so it is neither committed nor pushed."""


class Stamp(Protocol):
    """The signature of `pandoscope.stamp.stamp`."""

    def __call__(
        self,
        directory: str,
        data: dict[str, str] | None = None,
        *,
        defaults: bool = False,
        vcs_ref: str | None = None,
    ) -> None:
        """Render the scaffold into ``directory``."""


def resolve_template_ref(ref: str, run: Run) -> str:
    """
    Return the full commit hash of the template's ``ref``: a tag, a branch or a commit.

    A full hash is its own commit.
    A tag wins over a branch of the same name, as in git;
    an annotated tag is peeled to its commit.
    Raises ValueError when the template has no tag or branch ``ref``,
    and what ``run`` raises.
    """
    if FULL_HASH.fullmatch(ref):
        return ref
    tag, branch = f"refs/tags/{ref}", f"refs/heads/{ref}"
    peeled = f"{tag}^{{}}"
    out = run(["git", "ls-remote", TEMPLATE_URL, tag, peeled, branch], None)
    refs: dict[str, str] = {}
    for line in out.splitlines():
        sha, _, name = line.partition("\t")
        refs[name] = sha
    for name in (peeled, tag, branch):
        if FULL_HASH.fullmatch(refs.get(name, "")):
            return refs[name]
    msg = (
        f"the template {TEMPLATE_URL} has no tag or branch {ref!r};"
        " name a tag, a branch or a full 40-hex commit"
        " (an entry's template_ref, or --template-ref)"
    )
    raise ValueError(msg)


def stamp_first_commit(
    owner: str,
    repo: Repo,
    workdir: Path,
    run: Run,
    stamp: Stamp,
    template_ref: str,
    commit: str,
    signer: Signer | None = None,
) -> None:
    """
    Stamp ``repo`` at ``commit``; push it as ``owner/repo``'s first commit on main.

    ``commit`` is the full hash ``template_ref`` resolved to (``resolve_template_ref``);
    stamping at the hash, not the ref, pins what copier renders.
    The stamp is made in a new directory under ``workdir``, prepared with
    ``git init -b main``, because the template's stamp tasks need a git work tree.
    The commit message is what a verifier needs to stamp again and compare
    (``stamp_message``).
    The push goes over HTTPS with gh's credential, whatever git protocol gh is set to.
    With a ``signer``, the commit is authored, committed and signed as it
    (its git config file gives the key), and pushed only when it is.
    Raises ValueError when the directory exists already,
    or when the stamp records no template commit or another one than ``commit``;
    StampRefused, before the commit, when the stamp fails its own hooks
    (``check_hooks``); and what ``run`` and ``stamp`` raise.
    """
    checkout = workdir / repo.name
    if checkout.exists():
        msg = f"stamp dir {checkout} exists already; remove it or pass another workdir"
        raise ValueError(msg)
    run(["git", "init", "-b", "main", str(checkout)], None)
    stamp(str(checkout), repo.answers, defaults=True, vcs_ref=commit)
    answers = yaml.safe_load((checkout / ANSWERS_FILE).read_text()) or {}
    described = answers.get("_commit")
    if not described:
        msg = f"the stamp of {owner}/{repo.name} records no _commit in {ANSWERS_FILE}"
        raise ValueError(msg)
    abbreviated = ABBREVIATED.search(str(described))
    if abbreviated and not commit.startswith(abbreviated.group(1)):
        msg = (
            f"the stamp of {owner}/{repo.name} records _commit={described!r},"
            f" not the commit {commit} that {template_ref!r} resolved to"
        )
        raise ValueError(msg)
    message = stamp_message(repo, template_ref, commit, str(described), answers)
    run(["git", "add", "-A"], checkout)
    failed = check_hooks(checkout, run)
    if failed:
        raise StampRefused("\n".join(failed))
    if signer is None:
        run(["git", "commit", "-m", message], checkout)
    else:
        commit_as(checkout, signer, message, run)
    url = f"https://github.com/{owner}/{repo.name}.git"
    run(["git", *GH_CREDENTIAL, "push", url, "main"], checkout)


def commit_as(checkout: Path, signer: Signer, message: str, run: Run) -> None:
    """
    Commit what is staged in ``checkout`` as ``signer``: author, committer, signature.

    Its git config file gives the key. Raises ValueError, from ``require_signed``,
    when the commit is not ``signer``'s, signed; and what ``run`` raises.
    """
    run(
        [
            "git",
            "-c",
            f"include.path={signer.config}",
            "-c",
            f"user.name={signer.login}",
            "-c",
            f"user.email={signer.email}",
            "commit",
            "-S",
            f"--author={signer.identity}",
            "-m",
            message,
        ],
        checkout,
    )
    require_signed(checkout, signer, run)


# The files prek reads its hooks from; a stamp with neither has no hooks.
HOOK_CONFIGS = ("prek.toml", ".pre-commit-config.yaml")


def check_hooks(checkout: Path, run: Run) -> list[str]:
    """
    Run the stamp's own hooks over every file of ``checkout``, as the template CI does.

    Returns the summary of what failed, empty when every hook passed:
    one line per failing hook, then why the stamp is not committed.
    A stamp without a hook configuration (``HOOK_CONFIGS``) has no hooks to pass:
    prek is not run, which would refuse a directory without one.
    A host without prek fails too: the template installs no hooks without it,
    so ``git commit`` would check nothing.
    Raises what ``run`` raises for anything but a failing hook or a missing prek.
    """
    if not any((checkout / name).is_file() for name in HOOK_CONFIGS):
        return []
    try:
        run(["prek", "run", "--all-files"], checkout)
    except CommandNotFound:
        return [
            "not committed: prek is not installed, so the stamp's own hooks cannot run;"
            " install prek and re-run"
        ]
    except RuntimeError as error:
        return [
            *_failed_hooks(str(error)),
            "not committed: the stamp fails its own hooks"
            " (prek run --all-files, as the template's CI runs them)",
        ]
    return []


def _failed_hooks(output: str) -> list[str]:
    """
    The hooks prek's ``output`` reports as failed, one line each with its hook id.

    Without such a report, the last lines of ``output``.
    """
    lines = [line.removeprefix("stdout: ").rstrip() for line in output.splitlines()]
    failed = []
    for index, line in enumerate(lines):
        if not line.endswith("Failed"):
            continue
        name = line.removesuffix("Failed").rstrip(".").strip()
        ids = [
            following.removeprefix("- hook id: ")
            for following in lines[index + 1 : index + 3]
            if following.startswith("- hook id: ")
        ]
        failed.append(f"{name} (hook {ids[0]}) failed" if ids else f"{name} failed")
    return failed or [line for line in lines if line.strip()][-10:]


def stamp_message(
    repo: Repo,
    template_ref: str,
    commit: str,
    described: str,
    answers: dict[str, Any],
) -> str:
    """
    Return the stamp commit's message: every input a verifier needs to stamp again.

    It names the template, the ref, the full commit and copier's description of it,
    the copier version and its defaults, the inputs the entry passed,
    and every answer copier recorded, those a default gave included;
    last, what a second stamp of these inputs is expected to match.
    """
    recorded = {key: value for key, value in answers.items() if not key.startswith("_")}
    return (
        f"{STAMP_MESSAGE}\n\n"
        f"Template: {TEMPLATE_URL}\n"
        f"Ref: {template_ref}\n"
        f"Commit: {commit} ({described})\n"
        f"Copier: {copier_version()}, with defaults:"
        " a question the inputs leave open takes its default\n"
        f"Inputs:\n{_block(repo.answers)}"
        f"Answers ({ANSWERS_FILE}):\n{_block(recorded)}"
        f"{REPRODUCIBLE}\n"
    )


def _block(values: dict[str, Any]) -> str:
    """``values`` as YAML, sorted and indented by two: exact for every value type."""
    text = yaml.safe_dump(values, sort_keys=True, default_flow_style=False, width=1000)
    return "".join(f"  {line}\n" for line in text.splitlines())
