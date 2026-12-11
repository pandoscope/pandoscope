"""
The reconcilers' verdict vocabulary, shared by all four (#96).

One line per subject, one word in the first column, so a run is skimmed rather
than read and a diff of two runs is the drift. The words are the contract the
callers read (``ownreconcile``, ``reposync.reconcile_report``):

- ``OK``: already as declared, nothing to do.
- ``NOTE``: live state worth naming, outside what the reconciler owns.
- ``FIXED``: was wrong, this run changed it.
- ``DRIFT``: was wrong, this run did not change it.
- ``MANUAL``: was wrong and no reconciler can fix it: a person must act.
- ``UNREAD``: the forge refused a read, so what it names was not checked;
  the line ends in the forge's reason and asks nobody to act
  (a private repository the listing lacks is one too, ``syncscope``).

``DRIFT`` and ``MANUAL`` raise the drift count, which the exit code is built from:
0 converged (a dry run that found nothing, or a run that fixed everything),
1 drift remains, 2 the run stopped on a read it cannot do without or on a
refused narrowing, 3 the only problem is refused reads (not verified).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

# The width of the first column: the longest word and two spaces.
WIDTH = 8
DRIFT_REMAINS = "Drift remains — see DRIFT/MANUAL lines above."
NOT_VERIFIED = "Not verified — see the UNREAD lines above: what they name was not read."


@dataclass(frozen=True)
class Result:
    """What one reconciler run printed, in order, and its exit code."""

    code: int
    lines: list[str]


class Stop(Exception):
    """The run stops with exit 2: ``line`` names the refused narrowing or read."""

    def __init__(self, line: str) -> None:
        """Keep ``line``, the one line the stopped run ends with."""
        super().__init__(line)
        self.line = line


@dataclass
class Report:
    """The lines of one run and its counts; ``dry_run`` reports fixes undone."""

    dry_run: bool
    lines: list[str] = field(default_factory=list)
    drift: int = 0
    unread: int = 0
    # Whether a fix is in the part of the plan the owner chose (``apply org
    # --patch``); None: every fix is.
    gate: Callable[[str], bool] | None = None

    def say(self, text: str) -> None:
        """Print ``text`` as it is: a heading, a verdict."""
        self.lines.append(text)

    def ok(self, text: str) -> None:
        """Already as declared."""
        self.lines.append(f"{'OK':<{WIDTH}}{text}")

    def note(self, text: str) -> None:
        """Live state worth naming, outside what the reconciler owns."""
        self.lines.append(f"{'NOTE':<{WIDTH}}{text}")

    def fixed(self, text: str) -> None:
        """Was wrong, this run changed it."""
        self.lines.append(f"{'FIXED':<{WIDTH}}{text}")

    def drifted(self, text: str) -> None:
        """Was wrong, this run did not change it; raises the drift count."""
        self.lines.append(f"{'DRIFT':<{WIDTH}}{text}")
        self.drift += 1

    def manual(self, text: str) -> None:
        """Was wrong, and a person must act; raises the drift count."""
        self.lines.append(f"{'MANUAL':<{WIDTH}}{text}")
        self.drift += 1

    def unreadable(self, text: str) -> None:
        """A read the forge refused; raises the unread count, not the drift count."""
        self.lines.append(f"{'UNREAD':<{WIDTH}}{text}")
        self.unread += 1

    def apply(self, description: str, act: Callable[[], object]) -> None:
        """
        Fix what ``description`` names with ``act``, and say so.

        A dry run calls nothing and reports the fix as DRIFT "(would fix)".
        A fix ``gate`` keeps out is not made: a NOTE says so, and the reconcile's
        report, which keeps no NOTE, says nothing of it (#138).
        Raises what ``act`` raises.
        """
        # DECISION:ARCH — the writes follow the selection through this one
        # gate, keyed by the section and key the fix's words name
        # (``orgproject.fix_key``), so no reconciler decides twice.
        if self.gate is not None and not self.gate(description):
            self.note(f"{description}: left out, not staged")
            return
        if self.dry_run:
            self.drifted(f"{description} (would fix)")
            return
        act()
        self.fixed(description)

    def result(self, converged: str, remains: str = DRIFT_REMAINS) -> Result:
        """
        End the run: a blank line, then its verdict; return it with its exit code.

        1 with ``remains`` when a DRIFT or MANUAL line was printed;
        else 3 when an UNREAD line was, so a partly read run never says
        converged; else 0 with ``converged``.
        """
        self.say("")
        if self.drift:
            self.say(remains)
            return Result(1, self.lines)
        if self.unread:
            self.say(NOT_VERIFIED)
            return Result(3, self.lines)
        self.say(converged)
        return Result(0, self.lines)

    def stopped(self, stop: Stop) -> Result:
        """End a run that stopped: its lines so far, then the stop's line; exit 2."""
        return Result(2, [*self.lines, stop.line])
