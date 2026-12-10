"""
The subagent types of a role (pandoscope#139): agent definitions with a tool allowlist.

A profile lists the agent types its role may start under ``subagents:``.
The composer writes each type as an agent definition file
under ``~/.claude/agents``, where the harness reads custom agent types.
A type's file names its tools: the composer writes ``SUBAGENT_TOOLS``
into every type, so a subagent keeps file reading and writing,
search and the shell, and has no connector tool and no session tool.
The tool gate reads the list from the hooks file
and denies an Agent call whose type is not on it.
"""

from __future__ import annotations

from pathlib import Path

from pandoscope.reinset.profiles import Profile

SHIPPED = Path(__file__).parent / "subagents"
AGENTS_DIR = Path(".claude") / "agents"
SUBAGENT_TOOLS: tuple[str, ...] = ("Read", "Write", "Edit", "Glob", "Grep", "Bash")
MARKER = "# managedBy: pandoscope compose"


class SubagentError(Exception):
    """A profile whose subagent list is off the schema, or a type without a source."""


def role_subagents(profile: Profile) -> list[str]:
    """Return the agent types that ``profile`` lets its role start."""
    raise NotImplementedError


def definition(name: str) -> str:
    """Return the agent definition file of the shipped type ``name``."""
    raise NotImplementedError


def install_subagents(names: list[str], home: Path) -> tuple[list[str], list[str]]:
    """Write the definition file of each type in ``names``; return written, errors."""
    raise NotImplementedError


def remove_subagents(home: Path) -> list[str]:
    """Remove every definition file the composer wrote; return the removed names."""
    raise NotImplementedError
