"""The memory stores a role requires and the ones it can work without (meta#209)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from pandoscope.reinset.profiles import Profile


class StoreError(Exception):
    """A profile whose stores are off the schema."""


def role_stores(profile: Profile) -> tuple[list[str], list[str]]:
    """Return the required and the optional stores of ``profile``."""
    raise NotImplementedError


def missing_required(
    profile: Profile, env: Mapping[str, str], session_root: Path
) -> list[str]:
    """Return one reason per required store of ``profile`` that has no clone."""
    raise NotImplementedError
