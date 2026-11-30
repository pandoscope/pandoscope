"""The memory stores a role requires and the ones it can work without (meta#209)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from pandoscope.reinset.profiles import Profile

# The stores a session can have. Each has a variable <NAME>_URL that names
# its repository, and the harness clones the repository into the session
# root under the repository's name.
STORES = ("session-memory", "decision-memory", "evidence-memory")


class StoreError(Exception):
    """A profile whose stores are off the schema."""


def role_stores(profile: Profile) -> tuple[list[str], list[str]]:
    """
    Return the required and the optional stores of ``profile``.

    A profile lists ``stores: {required: [...], optional: [...]}``
    (decision 170).
    Raises StoreError when the key is missing or not a mapping,
    when a list is missing or not a list of names,
    and when a list names a store that is not in ``STORES``.
    """
    stores = profile.data.get("stores")
    if not isinstance(stores, dict):
        msg = f"the profile {profile.path} lists no stores"
        raise StoreError(msg)
    lists: list[list[str]] = []
    for kind in ("required", "optional"):
        names = stores.get(kind)
        if not isinstance(names, list):
            msg = f"the profile {profile.path} has no list of {kind} stores"
            raise StoreError(msg)
        for name in names:
            if name not in STORES:
                msg = (
                    f"the profile {profile.path} names the unknown store {name!r}; "
                    f"the stores are {', '.join(STORES)}"
                )
                raise StoreError(msg)
        lists.append([str(name) for name in names])
    return lists[0], lists[1]


def missing_required(
    profile: Profile, env: Mapping[str, str], session_root: Path
) -> list[str]:
    """
    Return one reason per required store of ``profile`` that has no clone.

    A store has a clone when its variable names a repository
    and the session root holds a git clone under that repository's name.
    A reason names the store and the variable, never the variable's value:
    a store URL is a secret.
    Raises StoreError as ``role_stores`` does.
    """
    required, _ = role_stores(profile)
    reasons = []
    for store in required:
        variable = url_variable(store)
        url = env.get(variable, "")
        if not url:
            why = f"{variable} is not set"
        else:
            clone = session_root / repository_name(url)
            if (clone / ".git").exists():
                continue
            why = f"there is no clone at {clone}"
        reasons.append(
            f"the role {profile.role} requires the store {store}, and {why}; "
            "the store must be one of the session's sources"
        )
    return reasons


def url_variable(store: str) -> str:
    """Return the variable that names the repository of ``store``."""
    return store.upper().replace("-", "_") + "_URL"


def repository_name(url: str) -> str:
    """Return the name of the repository that ``url`` names, without ``.git``."""
    return url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
