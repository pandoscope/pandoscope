"""The copier answers file that a repository's default branch holds."""

from __future__ import annotations

import base64
import json

import yaml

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


def subtemplate(owner: str, name: str, answers: str) -> str | None:
    """
    Return the subtemplate that the answers file of ``owner/name`` names.

    ``answers`` is the file's text. None where it names none.
    Raises ValueError, naming the repository, for a text that is not YAML.
    """
    try:
        data = yaml.safe_load(answers)
    except yaml.YAMLError as error:
        msg = f"{ANSWERS_FILE} of {owner}/{name} does not parse: {error}"
        raise ValueError(msg) from error
    named = data.get("agentic_subtemplate") if isinstance(data, dict) else None
    return named if isinstance(named, str) else None
