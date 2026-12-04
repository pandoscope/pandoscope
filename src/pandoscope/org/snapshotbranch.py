"""
The branch of a snapshot pull request of its own (finding 7 of the trial of #86).

Once the config has merged, a snapshot without a config change goes in a pull
request of its own. Its branch follows the config repository's branch pattern,
read, as that repository's branch-name hook reads it, from ``KEYWORDS``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

KEYWORDS = ".github/reference-keywords.json"
# Where a branch name needs the number of the ticket its pull request references.
TICKET = "<ticket>"


def snapshot_branch(meta: Path, name: str, at: str) -> str:
    """
    Return the branch for a snapshot of ``name`` taken ``at`` (ISO 8601, UTC).

    The name is ``snapshot-<name>-<time>``; where the config repository's
    ``branch_pattern`` asks for the agent branch shape, it is
    ``claude/<ticket>-snapshot-<name>-<time>``, ``<ticket>`` left for the
    number of the ticket the pull request references.
    Raises ValueError when neither name matches the pattern,
    and what reading ``KEYWORDS`` raises.
    """
    # DECISION:SCOPE — the branch is named after the repository and the run's time,
    # so two such snapshots never share one.
    plain = f"snapshot-{name}-{at.replace('-', '').replace(':', '')[:-3]}Z"
    keywords = meta / KEYWORDS
    if not keywords.exists():
        # DECISION:FALLBACK — missing: the config repository's ticket-gate keywords.
        # In their place the plain name, as the branch-name hook, which then
        # holds a branch to no pattern either. The session is told by the branch
        # name itself. Test (test_snapshotbranch.py):
        # test_without_the_keywords_file_the_name_is_plain.
        return plain
    pattern = json.loads(keywords.read_text())["branch_pattern"]
    agent = f"claude/{TICKET}-{plain}"
    for branch, sample in ((plain, plain), (agent, agent.replace(TICKET, "1"))):
        if re.match(pattern, sample):
            return branch
    msg = (
        f"neither {plain} nor {agent} matches the branch_pattern {pattern!r}"
        f" of {keywords}: commit the snapshot on a branch that matches it"
    )
    raise ValueError(msg)
