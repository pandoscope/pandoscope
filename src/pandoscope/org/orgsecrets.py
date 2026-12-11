"""
The org's secrets as ``status org`` reports them: each file once, and the forge's copy.

A secret's material is a file in the secrets directory, never in the org file.
A file is looked at for its existence, size and modification time only, never read.
"""

from __future__ import annotations

import os
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pandoscope.org.member import ORG_FILE, SECRETS_DIR
from pandoscope.org.orgsection import KEY_SECRET, OrgSection, Secret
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


def newer(path: Path, updated_at: Any) -> bool:
    """
    Whether the file ``path`` was changed after the forge's secret was updated.

    The file's modification time is compared, in whole seconds as the forge
    names them, with ``updated_at``, the forge's update time of its copy:
    a file changed later holds material the forge has not had, and replaces it.
    An equal time, a file that cannot be looked at, or an update time that
    cannot be read is not newer: the forge's copy is left alone.
    The file is never read.
    """
    try:
        held = datetime.fromisoformat(str(updated_at))
        info = os.stat(path, follow_symlinks=False)
    except (ValueError, OSError):
        return False
    if held.tzinfo is None:
        held = held.replace(tzinfo=UTC)
    return int(info.st_mtime) > held.timestamp()


def changed_at(path: Path) -> str:
    """Return the file's modification time as the forge writes an update time."""
    mtime = os.stat(path, follow_symlinks=False).st_mtime
    return datetime.fromtimestamp(int(mtime), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def shown(path: Path) -> str:
    """
    Name ``path``, a file of the secrets directory, as the report shows it.

    Finding 5 of #137: relative to the config checkout, never the local path.
    """
    return f"{SECRETS_DIR}/{path.name}"


def replace_text(path: Path, *, done: bool = False) -> str:
    """The words of a secret replaced from ``path``, a newer file than its copy."""
    verb = "replaced it" if done else "would replace it"
    return f"the file is newer than the forge's secret: {verb} from {shown(path)}"


def secret_records(
    org: str, meta: Path, section: OrgSection, live: Any
) -> list[Record]:
    """
    Return the records of the org's secrets: each secret once.

    A secret whose file is empty or missing is MISSING, naming the file, its purpose
    and the secrets directory, and nothing else is said of it.
    A secret the org holds (scope ``all`` or ``except:``) is a NOTE of its update
    time where the forge holds it, and a CHANGE where it does not, or where its
    file is newer than the forge's copy (``newer``): apply replaces it then.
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
            records.append(_missing(what, path, secret, state))
            continue
        if secret.scope.startswith("only:") or not readable:
            continue
        held = live.get(secret.name)
        if held and newer(path, held["updated_at"]):
            records.append(
                Record(
                    what,
                    "CHANGE",
                    replace_text(path),
                    changed_at(path),
                    str(held["updated_at"]),
                )
            )
        elif held:
            text = (
                f"exists, updated {held['updated_at']}; its value cannot be read,"
                " so it is checked for existence, not for the value"
            )
            records.append(Record(what, "NOTE", text, observed=str(held["updated_at"])))
        else:
            text = f"would set from {shown(path)}"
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


def _missing(what: str, path: Path, secret: Secret, state: str) -> Record:
    purpose = f": {secret.purpose}" if secret.purpose else ""
    text = (
        f"file {path.name} is {state} in the secrets directory {SECRETS_DIR};"
        f" put its material into {shown(path)}{purpose}"
    )
    return Record(what, "MISSING", text, "filled", state)
