from __future__ import annotations

import email.message
import html
import inspect
import json
import re
import stat
import urllib.error
from collections.abc import Callable
from pathlib import Path

import pytest

from pandoscope.org import orgverbs
from pandoscope.org.botflow import create_release_bot
from pandoscope.org.releasebot import KEY_FILE, RECORD_FILE

from .fakes import FakeFetch

CONVERSION = {
    "id": 4711,
    "slug": "o-release-bot",
    "client_id": "Iv23abc",
    "client_secret": "not-kept",
    "name": "o-release-bot",
    "owner": {"login": "o", "type": "Organization"},
    "permissions": {
        "actions": "read",
        "contents": "write",
        "issues": "read",
        "metadata": "read",
        "organization_projects": "write",
        "pull_requests": "write",
        "workflows": "write",
    },
    "pem": "synthetic key material\n",
}
# What org.yml names; the fake app GitHub makes holds exactly that.
WANTED: dict[str, str] = dict(CONVERSION["permissions"])  # type: ignore[call-overload]
CONVERT = ("POST", "https://api.github.com/app-manifests/abc123/conversions")
PROBE = ("GET", "https://api.github.com/zen")
LOOKUP = ("GET", "https://api.github.com/apps/o-release-bot")
APPS = "https://github.com/organizations/o/settings/apps"
REDIRECTED = APPS + "?code=abc123&state={state}"


class AppsUnknown(FakeFetch):
    """
    GitHub's API without a public app of any name the tests use.

    Unless the table says so.
    """

    def __call__(self, method: str, url: str) -> bytes:
        if (
            method == "GET"
            and url.startswith("https://api.github.com/apps/")
            and (method, url) not in self.answers
        ):
            self.calls.append((method, url))
            raise urllib.error.HTTPError(
                url, 404, "Not Found", email.message.Message(), None
            )
        return super().__call__(method, url)


class Flow:
    def __init__(self) -> None:
        self.opened: list[str] = []
        self.page = ""
        self.page_mode = 0
        self.page_path: Path | None = None
        self.fetch = AppsUnknown(
            {CONVERT: json.dumps(CONVERSION).encode(), PROBE: b"ok"}
        )
        self.pastes = [REDIRECTED]
        self.prompts: list[str] = []
        self.on_browse: Callable[[], None] = lambda: None

    def browse(self, url: str) -> bool:
        self.on_browse()
        self.opened.append(url)
        if url.startswith("file://"):
            self.page_path = Path(url.removeprefix("file://"))
            self.page = self.page_path.read_text()
            self.page_mode = stat.S_IMODE(self.page_path.stat().st_mode)
        return True

    def state(self) -> str:
        """The state the manifest page sends GitHub."""
        found = re.search(r"[?&](?:amp;)?state=([^\"&]*)", self.page)
        assert found is not None
        return found.group(1)

    def ask(self, prompt: str) -> str:
        """Paste the next address, with the state the manifest page sent GitHub."""
        self.prompts.append(prompt)
        return self.pastes.pop(0).format(state=self.state())

    def manifest(self) -> dict[str, object]:
        value = re.search(r'name="manifest" value="([^"]*)"', self.page)
        assert value is not None
        parsed: dict[str, object] = json.loads(html.unescape(value.group(1)))
        return parsed


def go(flow: Flow, meta: Path, *extra: str) -> int:
    """Run the flow as apply org does; ``--name`` and ``--secrets`` stand in."""
    given = dict(zip(extra[::2], extra[1::2], strict=True))
    create_release_bot(
        "o",
        given.get("--name", "o-release-bot"),
        Path(given.get("--secrets", meta / ".secrets")),
        permissions=WANTED,
        fetch=flow.fetch,
        browse=flow.browse,
        ask=flow.ask,
    )
    return 0


def test_the_pasted_redirect_is_exchanged_and_the_key_kept(tmp_path: Path) -> None:
    flow = Flow()
    assert go(flow, tmp_path) == 0
    assert flow.fetch.calls == [PROBE, LOOKUP, CONVERT]
    assert (tmp_path / ".secrets" / KEY_FILE).read_text() == CONVERSION["pem"]
    assert flow.manifest()["redirect_url"] == APPS
    assert len(flow.prompts) == 1


def test_a_paste_that_is_not_the_redirect_is_asked_for_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()
    flow.pastes = [
        "https://github.com.evil.example/x?code=abc123&state={state}",
        REDIRECTED,
    ]
    assert go(flow, tmp_path) == 0
    assert len(flow.prompts) == 2
    assert flow.fetch.calls == [PROBE, LOOKUP, CONVERT]


def test_three_wrong_pastes_end_the_flow_and_point_at_the_orgs_apps(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()
    flow.pastes = [APPS + "?code=abc123&state=forged"] * 3
    with pytest.raises(ValueError, match="redirect"):
        go(flow, tmp_path)
    assert flow.fetch.calls == [PROBE, LOOKUP]
    assert APPS in capsys.readouterr().err
    assert flow.page_path is not None
    assert not flow.page_path.parent.exists()


def test_the_flow_creates_the_app_and_keeps_its_key_in_the_orgs_secrets(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()
    assert go(flow, tmp_path) == 0
    secrets = tmp_path / ".secrets"
    assert (secrets / KEY_FILE).read_text() == CONVERSION["pem"]
    assert json.loads((secrets / RECORD_FILE).read_text())["client_id"] == "Iv23abc"
    assert flow.opened[-1] == "https://github.com/apps/o-release-bot/installations/new"
    out = capsys.readouterr().err
    assert "synthetic key material" not in out
    assert "not-kept" not in out


def test_the_browser_gets_the_manifest_page_from_a_private_file_then_the_install_page(
    tmp_path: Path,
) -> None:
    flow = Flow()
    go(flow, tmp_path)
    assert flow.opened[0].startswith("file://")
    assert flow.opened[1:] == [
        "https://github.com/apps/o-release-bot/installations/new"
    ]
    assert flow.page_mode == 0o600
    assert flow.page_path is not None
    assert not flow.page_path.exists()
    app = flow.manifest()
    assert app["name"] == "o-release-bot"
    assert app["redirect_url"] == APPS
    assert len(flow.state()) >= 22


def test_the_name_flag_names_the_app(tmp_path: Path) -> None:
    flow = Flow()
    named = {**CONVERSION, "name": "ada-release-bot", "slug": "ada-release-bot"}
    flow.fetch.answers[CONVERT] = (json.dumps(named)).encode()
    go(flow, tmp_path, "--name", "ada-release-bot")
    assert flow.manifest()["name"] == "ada-release-bot"


def test_an_existing_key_stops_the_flow_before_anything_happens(tmp_path: Path) -> None:
    secrets = tmp_path / "s"
    secrets.mkdir()
    (secrets / KEY_FILE).write_text("the key in use\n")
    flow = Flow()
    with pytest.raises(FileExistsError, match=KEY_FILE):
        go(flow, tmp_path, "--secrets", str(secrets))
    assert flow.prompts == []
    assert flow.opened == []
    assert flow.fetch.calls == []


@pytest.mark.parametrize(
    ("change", "named"),
    [
        ({"owner": {"login": "attacker", "type": "User"}}, "attacker"),
        ({"name": "someone-elses-app"}, "someone-elses-app"),
        (
            {"permissions": {**CONVERSION["permissions"], "administration": "write"}},  # type: ignore[dict-item]
            "administration",
        ),
    ],
    ids=["foreign-owner", "other-name", "other-permissions"],
)
def test_an_app_that_is_not_the_one_asked_for_is_refused_and_nothing_kept(
    tmp_path: Path, change: dict[str, object], named: str
) -> None:
    flow = Flow()
    flow.fetch.answers[CONVERT] = (json.dumps({**CONVERSION, **change})).encode()
    with pytest.raises(ValueError, match=named):
        go(flow, tmp_path)
    secrets = tmp_path / ".secrets"
    assert not (secrets / KEY_FILE).exists()
    assert not (secrets / RECORD_FILE).exists()
    assert len(flow.opened) == 1


def test_a_seeded_directory_with_an_empty_key_placeholder_is_filled(
    tmp_path: Path,
) -> None:
    secrets = tmp_path / ".secrets"
    secrets.mkdir(parents=True)
    (secrets / KEY_FILE).write_text("")
    flow = Flow()
    assert go(flow, tmp_path) == 0
    assert (secrets / KEY_FILE).read_text() == CONVERSION["pem"]


def test_a_refused_conversion_shows_no_key_material(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()
    flow.fetch.answers[CONVERT] = (
        json.dumps({**CONVERSION, "slug": "x$(touch pwned)"})
    ).encode()
    with pytest.raises(ValueError) as error:
        go(flow, tmp_path)
    shown = str(error.value) + capsys.readouterr().err
    assert "synthetic key material" not in shown
    assert "not-kept" not in shown


@pytest.mark.parametrize(
    ("org", "extra", "named"),
    [
        ("../escape", (), "org"),
        ("o", ("--name", 'bot"><x'), "name"),
        ("o", ("--name", "x" * 35), "name"),
    ],
    ids=["org", "name-chars", "name-length"],
)
def test_odd_org_or_name_is_refused_before_the_flow(
    tmp_path: Path, org: str, extra: tuple[str, ...], named: str
) -> None:
    flow = Flow()
    given = dict(zip(extra[::2], extra[1::2], strict=True))
    name = given.get("--name", "o-release-bot")
    with pytest.raises(ValueError, match=named):
        create_release_bot(
            org,
            name,
            tmp_path,
            permissions=WANTED,
            fetch=flow.fetch,
            browse=flow.browse,
            ask=flow.ask,
        )
    assert flow.prompts == []
    assert flow.opened == []


def test_before_the_browser_opens_the_owner_learns_what_github_must_show(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = Flow()
    told: list[str] = []
    flow.on_browse = lambda: told.append(capsys.readouterr().err) if not told else None
    go(flow, tmp_path)
    before = told[0]
    assert "o-release-bot" in before
    assert "for o" in before
    assert APPS in before
    assert "do not paste" in before


def test_the_paste_is_read_without_echo() -> None:
    assert "ask=_paste" in inspect.getsource(orgverbs._browser_bot)
    assert "return getpass.getpass(prompt)" in inspect.getsource(orgverbs._paste)


def test_a_stray_file_in_the_page_directory_does_not_lose_the_code(
    tmp_path: Path,
) -> None:
    flow = Flow()

    def paste_and_litter(prompt: str) -> str:
        assert flow.page_path is not None
        (flow.page_path.parent / ".DS_Store").write_text("")
        return REDIRECTED.format(state=flow.state())

    flow.ask = paste_and_litter  # type: ignore[method-assign]
    assert go(flow, tmp_path) == 0
    assert flow.fetch.calls == [PROBE, LOOKUP, CONVERT]
    assert flow.page_path is not None
    assert not flow.page_path.parent.exists()


def test_a_secrets_directory_others_can_write_stops_the_flow_before_github(
    tmp_path: Path,
) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    shared.chmod(0o777)
    flow = Flow()
    with pytest.raises(ValueError, match="writable"):
        go(flow, tmp_path, "--secrets", str(shared))
    assert flow.opened == []
    assert flow.fetch.calls == []


def test_an_app_whose_slug_is_not_its_names_is_refused_and_not_installed(
    tmp_path: Path,
) -> None:
    flow = Flow()
    flow.fetch.answers[CONVERT] = (
        json.dumps({**CONVERSION, "slug": "evil-public-app"})
    ).encode()
    with pytest.raises(ValueError, match="slug"):
        go(flow, tmp_path)
    assert len(flow.opened) == 1
    assert not (tmp_path / ".secrets" / KEY_FILE).exists()


def test_the_code_reaches_no_command_line(tmp_path: Path) -> None:
    flow = Flow()
    assert go(flow, tmp_path) == 0
    assert flow.fetch.calls == [PROBE, LOOKUP, CONVERT]
    assert (tmp_path / ".secrets" / KEY_FILE).read_text() == CONVERSION["pem"]


def test_an_unreachable_github_api_stops_the_flow_before_the_browser(
    tmp_path: Path,
) -> None:
    flow = Flow()
    flow.fetch.answers[PROBE] = urllib.error.URLError("certificate verify failed")
    with pytest.raises(RuntimeError, match=r"api\.github\.com"):
        go(flow, tmp_path)
    assert flow.opened == []


@pytest.mark.parametrize("name", ["Ada Bot", "ada.bot", "ada_bot", "ada--bot", "ada-"])
def test_a_name_whose_slug_github_might_spell_differently_is_refused(
    tmp_path: Path, name: str
) -> None:
    flow = Flow()
    with pytest.raises(ValueError, match="name"):
        go(flow, tmp_path, "--name", name)
    assert flow.opened == []


def test_the_flows_lines_go_to_stderr_so_stdout_holds_only_records(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 5 of the sonnet review of #130: ``--json`` is one record per line."""
    flow = Flow()
    flow.pastes = [APPS + "?code=abc123&state=forged", REDIRECTED]
    assert go(flow, tmp_path) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Opening " in captured.err
    assert "That is not the address" in captured.err
