"""
The one YAML style the tool writes into a config repository.

Block style, mappings two spaces in, and a list two spaces in under its key,
as the config repository's yamllint (indentation, indent-sequences) wants it
(finding 8 of the trial of #86). The org file and the snapshots share it.
"""

from __future__ import annotations

import io
from typing import Any

from ruamel.yaml import YAML


def block_yaml() -> YAML:
    """Return a round-trip YAML that writes the tool's style, lines unwrapped."""
    found = YAML(typ="rt")
    found.indent(mapping=2, sequence=4, offset=2)
    found.width = 4096
    return found


def dump(data: Any) -> str:
    """Return ``data`` as YAML in the tool's style."""
    out = io.StringIO()
    block_yaml().dump(data, out)
    return out.getvalue()
