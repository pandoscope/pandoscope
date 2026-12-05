"""What org release-bot says when a run stops: where the app is and what to do."""

from __future__ import annotations

import builtins
import email.message
import json
import urllib.error
from pathlib import Path

import pytest

from pandoscope.org.releasebot import KEY_FILE

from .test_release_bot_command import (
    APPS,
    CONVERSION,
    CONVERT,
    LOOKUP,
    PROBE,
    REDIRECTED,
    Flow,
    go,
)


@pytest.mark.xfail(strict=True)
def test_input_that_ends_points_at_the_orgs_apps(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()

    def ended(prompt: str) -> str:
        raise EOFError

    flow.ask = ended  # type: ignore[method-assign]
    with pytest.raises(EOFError):
        go(flow, tmp_path)
    assert APPS in capsys.readouterr().out
    assert flow.fetch.calls == [PROBE, LOOKUP]


@pytest.mark.xfail(strict=True)
def test_a_failed_exchange_points_at_the_orgs_apps_and_never_shows_the_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()

    # An error that carries the code, as one naming the URL would.
    flow.fetch.answers[CONVERT] = urllib.error.URLError(f"{CONVERT[1]}: abc123 expired")
    with pytest.raises(RuntimeError) as error:
        go(flow, tmp_path)
    out = capsys.readouterr().out
    assert APPS in out
    assert "abc123" not in str(error.value) + out
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


@pytest.mark.xfail(strict=True)
def test_a_refusal_after_the_exchange_points_at_the_orgs_new_app(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()
    odd = {**CONVERSION, "owner": {"login": "o"}, "permissions": {"contents": "write"}}
    flow.fetch.answers[CONVERT] = (json.dumps(odd)).encode()
    with pytest.raises(ValueError):
        go(flow, tmp_path)
    out = capsys.readouterr().out
    assert "https://github.com/organizations/o/settings/apps/o-release-bot" in out
    assert "synthetic key material" not in out


@pytest.mark.xfail(strict=True)
def test_a_key_that_appears_during_the_wait_points_at_the_new_app(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()
    secrets = tmp_path / ".secrets" / "orgs" / "o"

    def second_run_won(prompt: str) -> str:
        secrets.mkdir(parents=True, mode=0o700, exist_ok=True)
        (secrets / KEY_FILE).write_text("another run's key\n")
        return REDIRECTED.format(state=flow.state())

    flow.ask = second_run_won  # type: ignore[method-assign]
    with pytest.raises(FileExistsError):
        go(flow, tmp_path)
    assert (
        "https://github.com/organizations/o/settings/apps/o-release-bot"
        in capsys.readouterr().out
    )
    assert (secrets / KEY_FILE).read_text() == "another run's key\n"


@pytest.mark.xfail(strict=True)
def test_a_stopped_flow_says_to_delete_the_app_not_to_generate_a_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()
    flow.pastes = [APPS + "?code=abc123&state=forged"] * 3
    with pytest.raises(ValueError):
        go(flow, tmp_path)
    out = capsys.readouterr().out
    assert "delete" in out
    assert "generate" not in out.lower()


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize(
    "answer",
    [
        '["synthetic key material"]',
        '"synthetic key material"',
        json.dumps({**CONVERSION, "owner": "o"}),
        json.dumps({**CONVERSION, "owner": [1]}),
    ],
    ids=["list", "string", "owner-string", "owner-list"],
)
def test_a_conversion_of_another_shape_is_refused_with_the_apps_note(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], answer: str
) -> None:
    flow = Flow()
    flow.fetch.answers[CONVERT] = (answer).encode()
    with pytest.raises(ValueError):
        go(flow, tmp_path)
    out = capsys.readouterr().out
    assert APPS in out
    assert "synthetic key material" not in out
    assert not (tmp_path / ".secrets" / "orgs" / "o" / KEY_FILE).exists()


@pytest.mark.xfail(strict=True)
def test_a_browser_that_fails_to_open_prints_no_app_note(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()

    def no_browser() -> None:
        raise OSError("no browser")

    flow.on_browse = no_browser
    with pytest.raises(OSError, match="no browser"):
        go(flow, tmp_path)
    assert "If GitHub created" not in capsys.readouterr().out


@pytest.mark.xfail(strict=True)
def test_an_interrupt_while_storing_still_points_at_the_new_app(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupted(*args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("pandoscope.org.releasebot._place", interrupted)
    flow = Flow()
    with pytest.raises(KeyboardInterrupt):
        go(flow, tmp_path)
    assert (
        "https://github.com/organizations/o/settings/apps/o-release-bot"
        in capsys.readouterr().out
    )


@pytest.mark.xfail(strict=True)
def test_a_key_kept_by_another_run_meanwhile_is_never_to_be_overwritten(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()
    secrets = tmp_path / ".secrets" / "orgs" / "o"

    def another_run_kept_its_key(prompt: str) -> str:
        secrets.mkdir(parents=True, mode=0o700, exist_ok=True)
        (secrets / KEY_FILE).write_text("another run's key\n")
        return REDIRECTED.format(state=flow.state())

    flow.ask = another_run_kept_its_key  # type: ignore[method-assign]
    with pytest.raises(FileExistsError):
        go(flow, tmp_path)
    out = capsys.readouterr().out
    assert "save it as" not in out
    assert "delete" in out


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize(
    "change",
    [
        {"permissions": {**CONVERSION["permissions"], "administration": "write"}},  # type: ignore[dict-item]
        {"owner": {"login": "attacker"}},
    ],
    ids=["in-org", "foreign-owner"],
)
def test_a_refused_app_is_to_be_deleted_never_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: dict[str, object]
) -> None:
    flow = Flow()
    flow.on_browse = lambda: (
        capsys.readouterr() and None
    )  # only what comes after counts
    flow.fetch.answers[CONVERT] = (json.dumps({**CONVERSION, **change})).encode()
    with pytest.raises(ValueError):
        go(flow, tmp_path)
    out = capsys.readouterr().out
    assert APPS in out
    assert "delete" in out.lower()
    assert "generate" not in out.lower()
    assert "save it as" not in out


@pytest.mark.xfail(strict=True)
def test_an_interrupt_after_the_key_landed_says_it_is_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from pandoscope.org import secretsdir

    real_sync = secretsdir.full_sync
    calls: list[int] = []

    def sync_then_interrupt(fd: int) -> None:
        calls.append(fd)
        real_sync(fd)
        if (
            len(calls) == 4
        ):  # record file, record dir, key file, then the key's directory
            raise KeyboardInterrupt

    monkeypatch.setattr(secretsdir, "full_sync", sync_then_interrupt)
    flow = Flow()
    with pytest.raises(KeyboardInterrupt):
        go(flow, tmp_path)
    assert (tmp_path / ".secrets" / "orgs" / "o" / KEY_FILE).read_text() == CONVERSION[
        "pem"
    ]
    out = capsys.readouterr().out
    assert "not kept" not in out
    assert "https://github.com/apps/o-release-bot/installations/new" in out


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("where", ["ask", "exchange"])
def test_an_interrupt_before_the_key_is_in_hand_names_the_apps_page_and_cleans_up(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], where: str
) -> None:
    flow = Flow()
    flow.on_browse = lambda: (
        capsys.readouterr() and None
    )  # only what comes after counts

    def interrupt(*args: object) -> str:
        raise KeyboardInterrupt

    if where == "ask":
        flow.ask = interrupt  # type: ignore[method-assign, assignment]
    else:
        flow.fetch.answers[CONVERT] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        go(flow, tmp_path)
    assert APPS in capsys.readouterr().out
    assert flow.page_path is not None
    assert not flow.page_path.parent.exists()


@pytest.mark.xfail(strict=True)
def test_a_failed_in_process_exchange_never_shows_the_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()
    flow.on_browse = lambda: (
        capsys.readouterr() and None
    )  # only what comes after counts
    flow.fetch.answers[CONVERT] = urllib.error.HTTPError(
        CONVERT[1], 500, "abc123 broke", email.message.Message(), None
    )
    with pytest.raises(RuntimeError) as error:
        go(flow, tmp_path)
    out = capsys.readouterr().out
    assert APPS in out
    assert "abc123" not in str(error.value) + out
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


@pytest.mark.xfail(strict=True)
def test_an_interrupt_before_the_app_is_checked_says_delete_without_blaming_the_app(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupted(*args: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("pandoscope.org.releasebot.check", interrupted)
    flow = Flow()
    flow.on_browse = lambda: (
        capsys.readouterr() and None
    )  # only what comes after counts
    with pytest.raises(KeyboardInterrupt):
        go(flow, tmp_path)
    out = capsys.readouterr().out
    assert "not the one asked for" not in out
    assert "https://github.com/organizations/o/settings/apps/o-release-bot" in out
    assert "delete" in out.lower()
    assert "generate" not in out.lower()


@pytest.mark.xfail(strict=True)
def test_an_interrupt_before_the_report_still_says_the_key_is_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    real_print = builtins.print

    def print_until_the_report(*args: object, **kwargs: object) -> None:
        if args and str(args[0]).startswith("Created "):
            raise KeyboardInterrupt
        real_print(*args, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(builtins, "print", print_until_the_report)
    flow = Flow()
    with pytest.raises(KeyboardInterrupt):
        go(flow, tmp_path)
    assert (tmp_path / ".secrets" / "orgs" / "o" / KEY_FILE).read_text() == CONVERSION[
        "pem"
    ]
    assert "holds the new app's key" in capsys.readouterr().out


@pytest.mark.xfail(strict=True)
def test_a_record_that_cannot_be_kept_says_how_org_init_finds_the_app(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()
    flow.on_browse = lambda: (
        capsys.readouterr() and None
    )  # only what comes after counts
    flow.fetch.answers[CONVERT] = json.dumps(
        {**CONVERSION, "client_id": "not a client id"}
    ).encode()
    with pytest.raises(ValueError, match="client"):
        go(flow, tmp_path)
    out = capsys.readouterr().out
    assert "--release-bot-app" in out
    assert "--release-bot-client-id" in out
