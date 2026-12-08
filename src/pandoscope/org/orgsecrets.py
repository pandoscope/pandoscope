"""
The org's secrets as ``status org`` reports them: each file once, and the forge's copy.

A secret's material is a file in the secrets directory, never in the org file.
A file is looked at for its existence and size only, never read.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Any

from pandoscope.org.member import ORG_FILE
from pandoscope.org.orgsection import KEY_SECRET, OrgSection, Secret
from pandoscope.org.ownreconcile import SECRETS_DIR
from pandoscope.org.records import Record


def file_state(path: Path) -> str:
    """
    Return ``filled``, ``empty`` or ``missing`` for a secret file, never reading it.

    A symlink or anything but a regular file counts as missing: the credentials
    sync must find a plain file there.
    """
    try:
        info = os.stat(path, follow_symlinks=False)
    except FileNotFoundError:
        return "missing"
    if not stat.S_ISREG(info.st_mode):
        return "missing"
    return "filled" if info.st_size else "empty"


def secret_records(
    org: str, meta: Path, section: OrgSection, live: Any
) -> list[Record]:
    """
    Return the records of the org's secrets: each secret once.

    A secret whose file is empty or missing is MISSING, naming the file, its purpose
    and the secrets directory, and nothing else is said of it.
    A secret the org holds (scope ``all`` or ``except:``) is a NOTE of its update
    time where the forge holds it, and a CHANGE where it does not.
    A secret on the forge that the section does not declare is MANUAL.
    ``live`` is the org's secrets as ``orgsnapshot.take`` reads them.
    """
    directory = meta / SECRETS_DIR
    readable = isinstance(live, dict) and "unreadable" not in live
    records: list[Record] = []
    for secret in section.all_secrets():
        what = f"{org} secrets {secret.name}"
        path = directory / secret.file
        state = file_state(path)
        if state != "filled":
            records.append(_missing(what, path, directory, secret, state))
            continue
        if secret.scope.startswith("only:") or not readable:
            continue
        held = live.get(secret.name)
        if held:
            text = (
                f"exists, updated {held['updated_at']}; its value cannot be read,"
                " so it is checked for existence, not for the value"
            )
            records.append(Record(what, "NOTE", text, observed=str(held["updated_at"])))
        else:
            text = f"would set from {path}"
            records.append(Record(what, "CHANGE", text, "present", "absent"))
    if not readable:
        reason = live.get("unreadable") if isinstance(live, dict) else live
        text = f"not read: {reason}"
        records.append(Record(f"{org} secrets", "UNREAD", text, grade="unknown"))
        return records
    # The bot's key is the section's own (KEY_SECRET), recorded or not yet:
    # the release bot's record says what to do with an unrecorded app.
    declared = {secret.name for secret in section.all_secrets()} | {KEY_SECRET}
    for name in sorted(set(live) - declared):
        text = (
            f"on the forge, not declared in {ORG_FILE}: declare it in"
            " org_settings.secrets, or delete it on the forge"
        )
        records.append(Record(f"{org} secrets {name}", "MANUAL", text))
    return records


def _missing(
    what: str, path: Path, directory: Path, secret: Secret, state: str
) -> Record:
    purpose = f": {secret.purpose}" if secret.purpose else ""
    text = (
        f"file {path.name} is {state} in the secrets directory {directory};"
        f" put its material into {path}{purpose}"
    )
    return Record(what, "MISSING", text, "filled", state)
