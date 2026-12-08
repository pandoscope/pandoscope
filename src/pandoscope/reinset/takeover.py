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

from pathlib import Path

TAKEN_OVER = Path(".claude") / "reinset" / "taken-over"


class Aside:
    """One run's place for what it takes over: ``<home>/<TAKEN_OVER>/<stamp>``."""

    def __init__(self, home: Path) -> None:
        raise NotImplementedError

    def keep(self, path: Path) -> Path:
        """
        Move ``path``, which lies below ``<home>/.claude``, aside; return its new path.

        The new path keeps the place below ``.claude``,
        so ``skills/<name>`` lands at ``<stamp>/skills/<name>``.
        Raises FileExistsError when that path exists already.
        """
        raise NotImplementedError
