"""
The release bot's app-manifest flow, as ``apply org`` runs it (ruling 3 of #96).

The first of ``apply org``'s writes, after the owner's approval, when
``org.yml`` names an app that does not exist yet: it opens the manifest page,
reads the address GitHub redirected to from the terminal, checks the app it
made (``releasebot.check``), keeps its key in the secrets directory, and opens
the install page. The checks and the key's keeping are ``releasebot``'s.
"""

from __future__ import annotations

import contextlib
import secrets as tokens
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pandoscope.org import botnotes, releasebot
from pandoscope.org.member import ORG_FILE


def create_release_bot(
    org: str,
    name: str,
    secrets: Path,
    *,
    permissions: dict[str, str],
    fetch: releasebot.Fetch,
    browse: Callable[[str], object],
    ask: Callable[[str], str],
) -> dict[str, Any]:
    """
    Create ``org``'s release bot ``name`` by the app-manifest flow; return its record.

    The record holds org, slug, app id and client ID (``releasebot.store_at``);
    the key goes to ``secrets`` and is never printed.
    Opens the manifest page and, once the app exists, its install page with
    ``browse``; ``ask`` reads the pasted address without echoing it.
    Raises ValueError before anything else for an org or a name of another shape,
    FileExistsError when ``secrets`` already holds
    a key, ValueError when a public app holds the name or the app GitHub made is
    not the one asked for, and what any step raises; each after a note on what
    is on the forge and on disk.
    """
    if not releasebot.LOGIN.fullmatch(org):
        msg = f"org={org!r} is not a GitHub org name"
        raise ValueError(msg)
    if not releasebot.APP_NAME.fullmatch(name):
        msg = (
            f"app name={name!r} is not a name the flow takes"
            " (up to 34 letters, digits and single inner hyphens)"
        )
        raise ValueError(msg)
    key = secrets / releasebot.KEY_FILE
    # DECISION:SEC — the secrets directory is checked and locked before
    # GitHub creates anything, and stays locked until the key is kept: a
    # directory that cannot take the key must not leave an app behind.
    with releasebot.secrets_directory(secrets) as directory:
        if releasebot.key_in_use_at(directory):
            msg = (
                f"{key} already holds a release-bot key, but {ORG_FILE} records"
                " no app: record the app's slug and client ID there,"
                " or move the key away to replace the app"
            )
            raise FileExistsError(msg)
        # Without a reachable API the exchange fails after GitHub created the app.
        releasebot.reach(fetch)
        # Only a public app shows here; GitHub's form is where a private one shows.
        if releasebot.public_app_named(name.lower(), fetch):
            msg = (
                f"app name={name!r} is taken by a public GitHub App;"
                f" choose another as release_bot.name in {ORG_FILE}"
            )
            raise ValueError(msg)
        conversion = _converted(
            org,
            name,
            key,
            permissions=permissions,
            fetch=fetch,
            show=lambda page: browse(page.as_uri()),
            ask=ask,
        )
        checked = refused = False
        try:
            try:
                releasebot.check(conversion, org, name, permissions)
            except ValueError:
                refused = True
                _say(botnotes.refused_note(conversion, org, name, permissions))
                raise
            checked = True
            record = releasebot.store_at(directory, secrets, conversion, org)
        except BaseException as error:
            # Say what is on disk now, not what the exception suggests.
            if not refused:
                _say(
                    _stopped_note(
                        directory, conversion, org, key, checked=checked, error=error
                    )
                )
            raise
    browse(releasebot.install_url(record["slug"]))
    return record


def _say(line: str) -> None:
    """
    Print one of the flow's lines to stderr.

    Stdout holds ``apply org``'s records only, one JSON record per line under
    ``--json`` (finding 5 of the sonnet review of #130).
    """
    print(line, file=sys.stderr)


def _stopped_note(
    directory: int,
    conversion: dict[str, Any],
    org: str,
    key: Path,
    *,
    checked: bool,
    error: BaseException,
) -> str:
    """
    Return the note for a run that stopped after the conversion.

    The note follows from what is on disk.
    """
    if not releasebot.key_in_use_at(directory):
        if not checked:
            return botnotes.unchecked_note(conversion, org)
        recorded = releasebot.record_at(directory)
        return botnotes.lost_key_note(conversion, org, key, recorded=recorded)
    if isinstance(error, FileExistsError):
        return botnotes.lost_key_note(conversion, org, key, key_in_use=True)
    return botnotes.kept_note(conversion, org, key)


def _converted(
    org: str,
    name: str,
    key: Path,
    *,
    permissions: dict[str, str],
    fetch: releasebot.Fetch,
    show: Callable[[Path], object],
    ask: Callable[[str], str],
) -> dict[str, Any]:
    """
    Send the manifest through the browser and read the pasted redirect.

    Returns GitHub's conversion.
    """
    state = tokens.token_urlsafe(24)
    # DECISION:SEC — GitHub sends the browser back to the org's own apps
    # page and the principal pastes that address: no local port to squat,
    # no local server to flood.
    apps = releasebot.apps_url(org)
    app = releasebot.manifest(org, name, apps, permissions)
    sent = False
    try:
        page = releasebot.page_file(releasebot.form_page(org, app, state))
        try:
            _say(f"Opening {page}: it sends the manifest of {name} to GitHub.")
            _say(
                f"On GitHub, check that the page creates {name} for {org},"
                ' then confirm "Create GitHub App".'
            )
            _say(
                f"GitHub then opens {apps}?code=…&state=…:"
                " paste that address here (it is not shown)."
            )
            _say(
                "If the browser lands anywhere else, do not paste:"
                f" delete any new app at {apps} and run again."
            )
            _say(
                f"If GitHub says the name {name} is taken, do not change it there:"
                f" close the tab, press Ctrl-C, change release_bot.name in {ORG_FILE}"
                " and run again."
            )
            show(page)
            sent = True
            code = _pasted_code(ask, org, state)
        finally:
            # Best effort: a stray file in the directory must not cost the code.
            with contextlib.suppress(OSError):
                page.unlink(missing_ok=True)
            shutil.rmtree(page.parent, ignore_errors=True)
        return releasebot.convert(code, fetch)
    except BaseException:
        if sent:
            # Whether GitHub created the app is unknown here: say where to look.
            _say(botnotes.unconverted_note(org, name, key))
        raise


def _pasted_code(
    ask: Callable[[str], str], org: str, state: str, tries: int = 3
) -> str:
    """
    Return the code from the redirect address the principal pastes.

    Asks up to ``tries`` times.
    """
    apps = releasebot.apps_url(org)
    for _ in range(tries):
        code = releasebot.pasted_code(
            ask(f"Paste the address of {apps} as GitHub shows it: "), org, state
        )
        if code is not None:
            return code
        _say(
            "That is not the address GitHub redirected this flow to"
            f" ({apps}?code=…&state=…)."
        )
    msg = f"{tries} pasted addresses were not this flow's redirect to {apps}"
    raise ValueError(msg)
