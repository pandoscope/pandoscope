"""The copier answers file that a repository's default branch holds."""

from __future__ import annotations

import base64
import json

from pandoscope.org.forge import Run
from pandoscope.org.seed import ANSWERS_FILE


def answers_file(owner: str, name: str, run: Run) -> str | None:
    """
    Return the text of the answers file on ``owner/name``'s default branch.

    None when the branch holds none.
    Raises what ``run`` raises for anything but an absent file.
    """
    try:
        out = run(["gh", "api", f"repos/{owner}/{name}/contents/{ANSWERS_FILE}"], None)
    except RuntimeError as error:
        if "HTTP 404" not in str(error):
            raise
        return None
    return base64.b64decode(json.loads(out)["content"]).decode()
