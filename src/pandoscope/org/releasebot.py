"""
Create an org's release-bot GitHub App through GitHub's app-manifest flow.

The flow needs two confirmations in the principal's browser and one paste:
the page `form_page` renders posts the manifest to GitHub, the principal
confirms "Create GitHub App", and GitHub redirects to the org's apps
settings page with a one-time code in the address. The principal pastes
that address into the terminal; `pasted_code` takes the code from it and
`convert` exchanges it for the app's credentials.
`store` keeps the private key where the credentials sync reads it.
Installing the app on the org has no API; `install_url` is the second
confirmation.
Flow authority: GitHub's "Registering a GitHub App from a manifest" docs.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

KEY_FILE = "RELEASE_BOT_PRIVATE_KEY.pem"
# How long a run waits for another run's lock on the secrets directory, in seconds.
LOCK_WAIT = 5.0
RECORD_FILE = "release-bot.json"


@contextlib.contextmanager
def secrets_directory(secrets: Path) -> Iterator[int]:
    """
    Open, check and lock ``secrets`` (creating it 0700); yield its descriptor.

    The lock is held until the block ends: one run per directory.
    Raises ValueError when the directory or one above it fails its check,
    or another run holds the lock beyond ``LOCK_WAIT``.
    """
    raise NotImplementedError


def key_in_use_at(directory: int) -> bool:
    """Return whether the open ``directory`` holds a key, not just the placeholder."""
    raise NotImplementedError


def record_at(directory: int) -> bool:
    """Return whether the open secrets ``directory`` holds a release-bot record."""
    raise NotImplementedError


def store(secrets: Path, conversion: dict[str, Any], org: str) -> dict[str, Any]:
    """Keep ``org``'s app's key and record under ``secrets`` as `store_at` does."""
    raise NotImplementedError


def store_at(
    directory: int, secrets: Path, conversion: dict[str, Any], org: str
) -> dict[str, Any]:
    """
    Keep ``org``'s app's private key and record; return the record.

    They go into the open, locked ``directory``.
    ``secrets`` is the directory's path, for messages. The key goes to
    ``KEY_FILE`` with mode 0600; org, slug, app id and client ID go to
    ``RECORD_FILE``, first. The client secret is not kept.
    Raises ValueError naming the field when the conversion lacks the key or
    holds a slug, app id or client ID of another shape, before anything is
    written, and FileExistsError when the directory already holds a key.
    """
    raise NotImplementedError


def recorded(secrets: Path, org: str) -> dict[str, Any] | None:
    """Return the release bot ``store`` recorded for ``org`` in ``secrets``, or None."""
    raise NotImplementedError
