"""
The subagent types of a role (pandoscope#139): agent definitions with a tool allowlist.

A profile lists the agent types its role may start under ``subagents:``.
The composer writes each type as an agent definition file
under ``~/.claude/agents``, where the harness reads custom agent types.
A type's file names its tools: the composer writes ``SUBAGENT_TOOLS``
into every type, so a subagent keeps file reading and writing,
search and the shell, and has no connector tool and no session tool.
The composer renders the list into the gate data,
and the environment's tool gate reads it there.
What the tool gate does with an unlisted type is the environment's choice.
By default the tool gate records a call of a type that it does not expect,
and lets the call run.

Each written file carries ``MARKER`` as the first line of its frontmatter,
a YAML comment that the harness ignores.
The next run replaces or removes a marked file
and never touches a file without the marker.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from pandoscope.reinset.profiles import Profile

SHIPPED = Path(__file__).parent / "subagents"
AGENTS_DIR = Path(".claude") / "agents"
# S1Q6 (decision 121): a subagent keeps the tools that write files
# and loses the tools that push or post.
# An allowlist leaves out every connector tool and every session tool,
# Agent included, so a subagent starts no subagent of its own.
SUBAGENT_TOOLS: tuple[str, ...] = ("Read", "Write", "Edit", "Glob", "Grep", "Bash")
MARKER = "# managedBy: pandoscope compose"
# The key of the gate in the hooks file that lists the types the role may start.
SUBAGENTS_KEY = "subagents"


class SubagentError(Exception):
    """A profile whose subagent list is off the schema, or a type without a source."""


def shipped_types() -> list[str]:
    """Return the names of the shipped agent types, sorted."""
    return sorted(path.stem for path in SHIPPED.glob("*.yml"))


def role_subagents(profile: Profile) -> list[str]:
    """
    Return the agent types that ``profile`` lets its role start.

    A profile lists ``subagents: [<type>, ...]``; an empty list starts none.
    Raises SubagentError when the key is missing or not a list,
    and when the list names a type that ``SHIPPED`` has no file for.
    """
    names = profile.data.get("subagents")
    if not isinstance(names, list):
        msg = (
            f"the profile {profile.path} lists no subagents; "
            "it needs `subagents: [...]`, an empty list when the role starts none"
        )
        raise SubagentError(msg)
    known = shipped_types()
    for name in names:
        if name not in known:
            msg = (
                f"the profile {profile.path} names the unknown subagent type "
                f"{name!r}; the types are {', '.join(known)}"
            )
            raise SubagentError(msg)
    return [str(name) for name in names]


def definition(name: str) -> str:
    """
    Return the agent definition file of the shipped type ``name``.

    The frontmatter holds ``MARKER``, the name, the type's description,
    ``SUBAGENT_TOOLS`` and the parent's model; the body is the type's prompt.
    Raises SubagentError when ``SHIPPED`` has no file for ``name``,
    or when the file lacks a description or a prompt.
    """
    source = SHIPPED / f"{name}.yml"
    if not source.is_file():
        msg = f"the subagent type {name!r} has no source at {source}"
        raise SubagentError(msg)
    data = yaml.safe_load(source.read_text())
    for key in ("description", "prompt"):
        if not isinstance(data, dict) or not data.get(key):
            msg = f"the subagent type {name!r} at {source} has no {key}"
            raise SubagentError(msg)
    frontmatter = {
        "name": name,
        "description": str(data["description"]).strip(),
        "tools": ", ".join(SUBAGENT_TOOLS),
        "model": "inherit",
    }
    head = yaml.safe_dump(frontmatter, sort_keys=False, width=1000)
    return f"---\n{MARKER}\n{head}---\n{str(data['prompt']).strip()}\n"


def _managed(path: Path) -> bool:
    lines = path.read_text().splitlines()
    return len(lines) > 1 and lines[0] == "---" and lines[1] == MARKER


def install_subagents(names: list[str], home: Path) -> tuple[list[str], list[str]]:
    """
    Write the definition file of each type in ``names``; return written, errors.

    Each type lands at ``home/.claude/agents/<name>.md``.
    A file of that name without the marker is an error, and stays as it is.
    Every marked file that ``names`` does not name is removed.
    Raises SubagentError as ``definition`` does.
    """
    agents = home / AGENTS_DIR
    written: list[str] = []
    errors: list[str] = []
    for name in names:
        target = agents / f"{name}.md"
        if target.exists() and not _managed(target):
            errors.append(
                f"{target} exists and is not managed by pandoscope compose "
                "— not overwriting"
            )
            continue
        text = definition(name)
        agents.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        written.append(name)
    _remove_marked(agents, keep=names)
    return written, errors


def remove_subagents(home: Path) -> list[str]:
    """
    Remove every definition file the composer wrote; return the removed names.

    A file without the marker stays. The names are sorted.
    """
    return _remove_marked(home / AGENTS_DIR, keep=[])


def _remove_marked(agents: Path, keep: list[str]) -> list[str]:
    removed: list[str] = []
    if not agents.is_dir():
        return removed
    for path in sorted(agents.glob("*.md")):
        if path.stem not in keep and _managed(path):
            path.unlink()
            removed.append(path.stem)
    return removed
