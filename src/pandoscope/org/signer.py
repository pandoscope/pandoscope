"""
Who authors and signs a stamp commit: the org's agent account (#75, 2026-11-30).

The principal's ruling on finding 3 of the trial of #86: the stamp commit is
authored and signed by the agent the org file names, never by whoever runs
``apply``. Author and committer are the agent's login and its noreply address
on the forge; the signature is an SSH signature with a key the forge holds
as one of the agent's signing keys.
The snapshot commit that ``apply`` prints for the owner to run is the agent's
the same way (the principal, 2026-12-04): ``signing_config`` and ``agent_email``
give what its command names.

Where the owner's device keeps the agent's signing key is the git config file
``AGENT_GITCONFIG`` in the config checkout's secrets directory, which git
ignores there. It sets ``gpg.format = ssh`` and ``user.signingkey``:
the path, absolute or under ``~``, of the agent's public signing key
(its private key in ssh-agent) or of its private key with the ``.pub`` beside it,
or the key itself as ``key::<type> <base64>``.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from pandoscope.org.forge import Run

# The agent's git config file, under the config checkout's secrets directory.
AGENT_GITCONFIG = ".secrets/agent.gitconfig"
# What would put another identity on the commit than the one apply gives it.
IDENTITY_ENV = (
    "GIT_AUTHOR_NAME",
    "GIT_AUTHOR_EMAIL",
    "GIT_COMMITTER_NAME",
    "GIT_COMMITTER_EMAIL",
)


class SignerSetup(ValueError):
    """
    The org's agent cannot author and sign a stamp on this device; the message says why.

    The owner has a step to take, named in the message: nothing about the input
    is wrong, so ``apply`` refuses with it after the plan.
    """


@dataclass(frozen=True)
class Signer:
    """The agent a stamp commit is authored and signed by, and its git config file."""

    login: str
    email: str
    config: Path

    @property
    def identity(self) -> str:
        """Return ``<login> <email>``, as git names an author."""
        return f"{self.login} <{self.email}>"


def agent_signer(
    meta: Path,
    agent: str,
    *,
    run: Run,
    git: Run,
    env: Mapping[str, str] = os.environ,
) -> Signer:
    """
    Return the signer of ``meta``'s stamp commits: ``agent``, with its signing key.

    The signer's config is an absolute path, so git finds it from any directory.
    Before it returns, ``run`` makes a trial signature with the key and the
    program git signs the stamp commit with: a write needs a signature that is made.
    Raises SignerSetup, naming what to set up, when ``AGENT_GITCONFIG`` is missing,
    does not set ``gpg.format = ssh`` and a signing key, names a key that cannot
    be read, that is not one of ``agent``'s SSH signing keys on the forge,
    or that the program git signs with cannot sign with,
    or when ``env`` sets another author or committer;
    and what ``run`` and ``git`` raise.
    """
    config, key = signing_config(meta, agent, git=git)
    public = _public_key(key, config)
    listed = json.loads(run(["gh", "api", f"users/{agent}/ssh_signing_keys"], None))
    if not any(_same(public, str(item["key"])) for item in listed):
        msg = (
            f"the signing key {key} of {config} is not one of {agent}'s SSH signing"
            f" keys on the forge: add it to {agent}'s account as a signing key"
            " (Settings -> SSH and GPG keys), or name one that is"
        )
        raise SignerSetup(msg)
    others = [name for name in IDENTITY_ENV if env.get(name)]
    if others:
        msg = (
            f"{', '.join(others)} set in the environment would put another identity"
            f" on the stamp commit than {agent}'s: unset them, then run apply again"
        )
        raise SignerSetup(msg)
    _trial_sign(key, public, config, run=run, git=git)
    return Signer(agent, agent_email(agent, run), config)


def signing_config(meta: Path, agent: str, *, git: Run) -> tuple[Path, str]:
    """
    Return ``agent``'s git config file under ``meta`` and the signing key it names.

    The path is absolute, so git finds the file from any directory.
    Raises SignerSetup, naming what to set up, when ``AGENT_GITCONFIG`` is missing
    or does not set ``gpg.format = ssh`` and a signing key; and what ``git`` raises.
    """
    # Finding 4 of the mythos review of #86: git reads a relative include.path
    # from the stamp's directory, where the config is not.
    config = (meta / AGENT_GITCONFIG).absolute()
    setup = (
        f"write {config} with `[gpg] format = ssh` and `[user] signingkey = <the path"
        f" of {agent}'s public SSH signing key>`, a key the forge holds for {agent}"
        " as a signing key"
    )
    if not config.exists():
        msg = (
            f"apply signs the stamp commit as the org's agent {agent},"
            f" and {config} is missing: {setup}"
        )
        raise SignerSetup(msg)
    found = _setting(git, config, "gpg.format")
    key = _setting(git, config, "user.signingkey")
    if found != "ssh" or not key:
        msg = (
            f"{config} sets gpg.format={found!r} and user.signingkey={key!r};"
            f" apply signs the stamp commit with an SSH key: {setup}"
        )
        raise SignerSetup(msg)
    return config, key


def agent_email(agent: str, run: Run) -> str:
    """Return ``agent``'s noreply address on the forge; raises what ``run`` raises."""
    uid = run(["gh", "api", f"users/{agent}", "--jq", ".id"], None).strip()
    return f"{uid}+{agent}@users.noreply.github.com"


def _setting(git: Run, config: Path, key: str) -> str:
    """Return ``key`` of the git config file ``config``; empty when it is not set."""
    out = git(["git", "config", "--file", str(config), "--default", "", key], None)
    return out.strip()


def _public_key(key: str, config: Path) -> str:
    """
    Return the public key ``user.signingkey`` names, as ``<type> <base64>``.

    Raises SignerSetup for a relative path, which git would read from the stamp's
    directory, and for a key file that does not exist.
    """
    if key.startswith("key::"):
        return key.removeprefix("key::")
    path = Path(key).expanduser()
    if not path.is_absolute():
        msg = (
            f"{config} names the signing key {key!r} by a relative path;"
            " name it by an absolute path, or one under ~"
        )
        raise SignerSetup(msg)
    public = path if path.suffix == ".pub" else path.with_name(f"{path.name}.pub")
    if not public.exists():
        msg = f"{config} names the signing key {key}, and {public} does not exist"
        raise SignerSetup(msg)
    return public.read_text()


def _trial_sign(key: str, public: str, config: Path, *, run: Run, git: Run) -> None:
    """
    Sign a scratch file with ``key`` as git signs a commit: ``<program> -Y sign``.

    ``key`` is ``user.signingkey`` of ``config``; ``public`` its public key.
    The program is ``gpg.ssh.program`` as git reads it with ``config`` included,
    the way the stamp commit includes it, else ``ssh-keygen``.
    A public key file signs through ssh-agent, a private key file by itself,
    and a key given as itself is written to a scratch file first, as git does.
    Finding 4 of the mythos review of #86: the forge's key list does not show
    that a signature can be made, and the create must not come before one.
    Raises SignerSetup naming the key and the program when the signature fails,
    with what the program said; what ``run`` and ``git`` raise otherwise.
    """
    with tempfile.TemporaryDirectory(prefix="pandoscope-sign-") as scratch:
        where = Path(scratch)
        program = _program(config, where, git)
        signed = where / "trial"
        signed.write_text("pandoscope: a trial signature before any write\n")
        if key.startswith("key::"):
            keyfile = where / "key.pub"
            keyfile.write_text(f"{public}\n")
        else:
            keyfile = Path(key).expanduser()
        cmd = [program, "-Y", "sign", "-n", "git", "-f", str(keyfile)]
        try:
            run([*cmd, str(signed)], None)
        except RuntimeError as error:
            msg = (
                f"the signing key {key} of {config} cannot sign with {program}:"
                " its private half must be loadable (ssh-agent): add it with"
                f" `ssh-add <its private key>`, or name a gpg.ssh.program that"
                f" holds it, then run apply again; {program} said: {error}"
            )
            raise SignerSetup(msg) from error


def _program(config: Path, scratch: Path, git: Run) -> str:
    """
    Return the program git signs the stamp commit with: ``gpg.ssh.program``.

    Finding 2 of the second mythos review of #86: the trial ran ssh-keygen
    whatever git signs with. Git reads the setting as the stamp commit does,
    with ``config`` included after the global config; ``scratch`` is no
    repository, as the stamp's new one sets nothing. ``ssh-keygen`` when unset.
    Raises what ``git`` raises.
    """
    cmd = ["git", "-c", f"include.path={config}", "config", "--type=path"]
    cmd += ["--default", "ssh-keygen", "gpg.ssh.program"]
    return git(cmd, scratch).strip()


def _same(one: str, other: str) -> bool:
    """Whether two public keys are one: the same type and the same key material."""
    return one.split()[:2] == other.split()[:2]


def require_signed(checkout: Path, signer: Signer, run: Run) -> None:
    """
    Refuse the commit at ``checkout``'s HEAD unless ``signer`` authored and signed it.

    Raises ValueError naming what the commit holds instead; and what ``run`` raises.
    """
    names = run(["git", "log", "-1", "--format=%an <%ae>%n%cn <%ce>"], checkout)
    body = run(["git", "cat-file", "-p", "HEAD"], checkout)
    found = [line.strip() for line in names.splitlines() if line.strip()]
    if found != [signer.identity, signer.identity] or "\ngpgsig " not in body:
        msg = (
            f"the stamp commit in {checkout} is authored and committed by {found},"
            f" {'signed' if 'gpgsig ' in body else 'unsigned'};"
            f" apply pushes it only as {signer.identity}, signed: not pushed"
        )
        raise ValueError(msg)
