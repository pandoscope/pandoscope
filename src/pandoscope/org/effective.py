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

from pandoscope.org.forge import Run
from pandoscope.org.member import Member


def screen(member: Member, *, run: Run, git: Run, template_ref: str) -> list[str]:
    """
    Return the last screen's lines for ``member``, its last line the apply command.

    Reads the forge, never writes it: the template's ref and questions,
    and the agent's membership of the org where readable.
    Raises what ``run`` raises for anything but a refused read.
    """
    raise NotImplementedError
