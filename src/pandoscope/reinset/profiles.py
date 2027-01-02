"""Role profiles: shipped by pandoscope, overridable whole-file by meta (D14)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from pandoscope.reinset.yaml_load import load_yaml

SHIPPED = Path(__file__).parent / "profiles"
META_OVERRIDE = Path("meta") / "reinset" / "profiles"


class ProfileError(Exception):
    """The file of a role profile does not load as YAML."""


@dataclass(frozen=True)
class Profile:
    """A loaded profile and the layer it came from."""

    role: str
    layer: str
    path: Path
    data: dict[str, Any]


def load_profile(role: str, session_root: Path) -> Profile:
    """
    Load ``<role>.yml``: meta's copy replaces the shipped one whole.

    Returns the profile with ``layer`` naming the winner (``meta`` or
    ``pandoscope``). Raises FileNotFoundError when neither layer has the
    role.
    Raises ProfileError when the winning file is not UTF-8,
    does not parse or holds a value that the loader cannot build;
    the error names the file and holds the reason.
    """
    layers = (
        ("meta", session_root / META_OVERRIDE / f"{role}.yml"),
        ("pandoscope", SHIPPED / f"{role}.yml"),
    )
    for layer, path in layers:
        if path.is_file():
            try:
                data = load_yaml(path.read_text())
            except (UnicodeDecodeError, yaml.YAMLError) as error:
                # The render quotes the reason in a reply of one line,
                # and the parser's message has several.
                said = " ".join(str(error).split())
                msg = f"profile {path} is no YAML: {said}"
                raise ProfileError(msg) from error
            if not isinstance(data, dict):
                msg = f"profile {path} is not a mapping"
                raise ValueError(msg)
            return Profile(role, layer, path, data)
    msg = f"no profile for role {role!r} in {[str(p) for _, p in layers]}"
    raise FileNotFoundError(msg)
