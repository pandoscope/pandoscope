"""
Retarget a reconciler conf of meta at another org.

Format authority: the confs under ``scripts/`` in the meta repo.
Settings, rulesets and collaborators reuse meta's own conf
and rewrite only what names the org (``orgconfs``).
Mirrored pair: a grammar change in meta's confs changes this module in the same arc.
"""

from __future__ import annotations

import re

ORG_LINE = re.compile(r'^ORG="[^"]*"$', re.MULTILINE)
EXCEPT_ENTRY = re.compile(r'^(\s*"[^"|]+)\|except:[^"]*"', re.MULTILINE)
SETTINGS_ARRAY = re.compile(r"^(SETTINGS=\(\n)(.*?)^\)", re.MULTILINE | re.DOTALL)


def retarget(conf: str, org: str) -> str:
    """
    Return ``conf`` with its ``ORG="..."`` line naming ``org``.

    Raises ValueError when ``conf`` has no ``ORG=`` line.
    """
    if not ORG_LINE.search(conf):
        msg = f"conf has no ORG= line to retarget to org={org!r}"
        raise ValueError(msg)
    return ORG_LINE.sub(f'ORG="{org}"', conf)


def retarget_excepts(conf: str, direct: list[str]) -> str:
    """
    Point every ``except:`` scope in ``conf`` at the ``direct`` repos.

    In meta every ``except:`` names the repos that take direct pushes,
    so the plan's direct-push repos replace it.
    With none, the entry widens to ``all``.
    """
    scope = f"except:{','.join(direct)}" if direct else "all"
    return EXCEPT_ENTRY.sub(rf'\1|{scope}"', conf)
