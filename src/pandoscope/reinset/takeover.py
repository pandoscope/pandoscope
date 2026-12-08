"""
Set aside what the composer takes over (pandoscope#127).

The safety switch ``pandoscope compose --force`` takes over a target
that the composer did not write,
and ``pandoscope restore-skill`` puts a composed skill directory back.
Neither deletes what stood there:
each moves it below ``~/.claude/reinset/taken-over/<stamp>/``,
outside ``~/.claude/skills``, where the harness reads no skill.
"""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path

TAKEN_OVER = Path(".claude") / "reinset" / "taken-over"


class Aside:
    """
    One run's place for what it takes over: ``<home>/<TAKEN_OVER>/<stamp>``.

    The stamp is the UTC time of the run to the microsecond.
    The place is created on the first ``keep``, so a run that keeps nothing
    writes nothing.
    """

    def __init__(self, home: Path) -> None:
        self.claude = home / ".claude"
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        self.root = home / TAKEN_OVER / stamp

    def keep(self, path: Path) -> Path:
        """
        Move ``path``, which lies below ``<home>/.claude``, aside; return its new path.

        The new path keeps the place below ``.claude``,
        so ``skills/<name>`` lands at ``<stamp>/skills/<name>``.
        Raises ValueError when ``path`` lies outside ``<home>/.claude``.
        Raises FileExistsError when that path exists already.
        Nothing moves when it raises.
        """
        if not path.is_relative_to(self.claude):
            msg = f"{path} lies outside {self.claude}, where nothing is taken over"
            raise ValueError(msg)
        kept = self.root / path.relative_to(self.claude)
        if kept.exists():
            msg = f"{kept} exists already, so {path} stays where it is"
            raise FileExistsError(msg)
        # DECISION:SCOPE — "takes over" (pandoscope#127) is read as move aside,
        # never delete: the directory may hold hand-made work, as the
        # forwarders of skills#318 did. Outside ~/.claude/skills, so the
        # harness loads no second copy of the skill.
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(path, kept)
        return kept
