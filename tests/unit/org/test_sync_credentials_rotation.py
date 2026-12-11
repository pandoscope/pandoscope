"""
The credentials reconciler replaces a secret whose file is newer than its copy.

A secret's content cannot be compared, but its file's modification time can be
compared with the forge's update time: a file changed later holds material the
forge has not had. Each case starts from a converged org
(``synchelp.credentials_org``) and moves the file's time.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from pandoscope.org.orgconf import OrgConf
from pandoscope.org.syncgh import SECRET_SET
from pandoscope.org.syncreport import Result

from .orgfake import OrgForge
from .synchelp import (
    AFTER,
    AT,
    BEFORE,
    UPDATED,
    context,
    credentials,
    credentials_org,
    log,
    material,
    text,
)

# A forge's copy updated after the file changed (AFTER): never replaced.
LATER = "2026-12-03T00:00:00Z"
NEWER = "the file is newer than the forge's secret"


def sync(
    forge: OrgForge,
    declared: OrgConf,
    secrets: Path,
    *,
    dry_run: bool = False,
    narrowed: str = "all",
) -> Result:
    ctx = context(forge, narrowed=narrowed, secrets=secrets)
    return credentials(declared, ctx, dry_run)


def secret_sets(forge: OrgForge) -> list[tuple[str, ...]]:
    """The secret writes, each through bash with the material on stdin."""
    return [cmd for cmd in forge.writes() if cmd[:2] == ("bash", "-c")]


def assert_material_unseen(forge: OrgForge, result: Result) -> None:
    """The material is in no argument of any call and in no line of the run."""
    assert all(cmd[2] == SECRET_SET for cmd in secret_sets(forge))
    assert not any("key material" in arg for cmd in forge.calls for arg in cmd)
    assert "key material" not in text(result)


@pytest.mark.xfail(strict=True, reason="red: #137 finding 5")
def test_a_newer_file_is_a_planned_replacement_of_the_org_secret_and_writes_nothing(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.repos["vault"].secrets["BOT_KEY"] = LATER
    material(tmp_path / "BOT_KEY.pem", AFTER)
    path = ".secrets/BOT_KEY.pem"

    result = sync(forge, declared, tmp_path, dry_run=True)

    assert result.code == 1
    assert (
        f"DRIFT   org secret BOT_KEY: {NEWER}: would replace it from {path} (would fix)"
    ) in result.lines
    assert "OK      vault secret BOT_KEY exists" in text(result)
    assert log(forge) == ""
    assert forge.org_secrets["BOT_KEY"] == UPDATED


@pytest.mark.xfail(strict=True, reason="red: #137 finding 5")
def test_a_newer_file_replaces_the_org_secret_once_with_the_material_on_stdin(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.repos["vault"].secrets["BOT_KEY"] = LATER
    material(tmp_path / "BOT_KEY.pem", AFTER)
    path = ".secrets/BOT_KEY.pem"

    result = sync(forge, declared, tmp_path)

    assert result.code == 0
    assert (
        f"FIXED   org secret BOT_KEY: {NEWER}: replaced it from {path}" in result.lines
    )
    assert log(forge) == "secret set BOT_KEY --org o --visibility all"
    assert len(secret_sets(forge)) == 1
    assert_material_unseen(forge, result)
    assert forge.org_secrets["BOT_KEY"] != UPDATED
    # The forge stamped the write: the file is no longer newer.
    again = sync(forge, declared, tmp_path, dry_run=True)
    assert again.code == 0, text(again)


@pytest.mark.xfail(strict=True, reason="red: #137 finding 5")
def test_a_newer_file_replaces_a_private_repos_copy_once_with_the_material_on_stdin(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.org_secrets["BOT_KEY"] = LATER
    material(tmp_path / "BOT_KEY.pem", AFTER)
    path = ".secrets/BOT_KEY.pem"

    planned = sync(forge, declared, tmp_path, dry_run=True)
    assert planned.code == 1
    assert (
        f"DRIFT   vault secret BOT_KEY: {NEWER}: would replace it from {path}"
        " (would fix)"
    ) in planned.lines
    assert log(forge) == ""

    result = sync(forge, declared, tmp_path)

    assert result.code == 0
    assert (
        f"FIXED   vault secret BOT_KEY: {NEWER}: replaced it from {path}"
        in result.lines
    )
    assert log(forge) == "secret set BOT_KEY --repo o/vault"
    assert len(secret_sets(forge)) == 1
    assert_material_unseen(forge, result)


@pytest.mark.parametrize("changed", [BEFORE, AT], ids=["older", "equal"])
def test_a_file_not_newer_than_the_forges_secret_writes_nothing(
    tmp_path: Path, changed: datetime
) -> None:
    forge, declared = credentials_org(tmp_path)
    material(tmp_path / "BOT_KEY.pem", changed)

    result = sync(forge, declared, tmp_path)

    assert result.code == 0
    assert (
        "OK      org secret BOT_KEY exists (content unverifiable, left as it is)"
        in result.lines
    )
    assert (
        "OK      vault secret BOT_KEY exists (content unverifiable, left as it is)"
        in result.lines
    )
    assert NEWER not in text(result)
    assert log(forge) == ""


def test_a_narrowed_run_replaces_its_repos_copy_and_leaves_the_org_secret_alone(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    material(tmp_path / "BOT_KEY.pem", AFTER)

    result = sync(forge, declared, tmp_path, narrowed="only:vault")

    assert result.code == 0
    assert log(forge) == "secret set BOT_KEY --repo o/vault"
    assert forge.org_secrets["BOT_KEY"] == UPDATED


def test_an_empty_file_newer_than_the_forges_secret_is_never_uploaded(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    material(tmp_path / "BOT_KEY.pem", AFTER, "")

    result = sync(forge, declared, tmp_path)

    assert result.code == 0
    assert NEWER not in text(result)
    assert log(forge) == ""


def test_a_shadowing_secret_is_never_deleted_beside_a_replacement(
    tmp_path: Path,
) -> None:
    forge, declared = credentials_org(tmp_path)
    forge.repos["webapp"].secrets["BOT_KEY"] = UPDATED
    material(tmp_path / "BOT_KEY.pem", AFTER)

    result = sync(forge, declared, tmp_path)

    assert result.code == 1
    assert (
        "DRIFT   webapp secret BOT_KEY: outside the credential's scope 'all'"
        " (its content cannot be read: delete it by hand once nothing relies on it)"
    ) in result.lines
    assert "BOT_KEY" in forge.repos["webapp"].secrets
    assert not any("delete" in word for cmd in secret_sets(forge) for word in cmd)
    assert not any(
        cmd[:3] == ("gh", "secret", "delete") or "secret delete" in " ".join(cmd)
        for cmd in forge.calls
    )
