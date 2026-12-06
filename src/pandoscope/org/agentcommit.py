"""
The commits the tool prints for the owner to run, as the org's agent's.

Every commit the tool makes or prints is authored and signed by the org's agent,
never with the owner's own key (the principal, 2026-12-04):
``apply`` prints the snapshot's commit this way.
The agent's signing setup is ``signer.signing_config``'s.
"""

from __future__ import annotations

from pathlib import Path

from pandoscope.org.forge import Run
from pandoscope.org.records import Record
from pandoscope.org.signer import (
    AGENT_GITCONFIG,
    SignerSetup,
    agent_email,
    signing_config,
)

# The git options that make a commit the org's agent's, and what the owner
# has to set up before the agent can sign, None when nothing (``as_agent``).
AsAgent = tuple[str, str | None]


def as_agent(meta: Path, agent: str, *, run: Run, git: Run) -> AsAgent:
    """
    Return the git options that make a commit in ``meta`` ``agent``'s, and its setup.

    The options name the agent's git config file, its login and its noreply
    address. The setup is what the owner has to do before the agent can sign,
    None when its config file is in place (``signer.signing_config``):
    git skips an include.path that is missing, and would sign as someone else.
    The key is not tried here: the owner runs the commit, and git says so there.
    Raises what ``run`` and ``git`` raise.
    """
    config = (meta / AGENT_GITCONFIG).absolute()
    email = agent_email(agent, run)
    options = f"-c include.path={config} -c user.name={agent} -c user.email={email}"
    try:
        signing_config(meta, agent, git=git)
    except SignerSetup as setup:
        return options, str(setup)
    return options, None


def commit_command(meta: Path, path: str, agent: AsAgent, message: str) -> str:
    """
    Return the commands that stage ``path`` in ``meta`` and commit it as ``agent``.

    ``message`` is the commit's message option as git takes it
    (``-F <file>`` or ``-m <message>``); the commit is signed (``-S``).
    """
    return f"git -C {meta} add {path} && git -C {meta} {agent[0]} commit -S {message}"


def commit_record(what: str, lead: str, commands: str, agent: AsAgent) -> Record:
    """
    Return the record that gives ``commands``, after ``lead``.

    MANUAL, naming the setup first, where the agent cannot sign yet:
    the owner has to act before the commands commit as the agent.
    """
    _, setup = agent
    if setup is None:
        return Record(what, "INFO", f"{lead}: {commands}")
    text = f"{lead}, once the org's agent can sign its commit ({setup}): {commands}"
    return Record(what, "MANUAL", text)
