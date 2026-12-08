"""The account an org command acts as (#96, ruling 11)."""

from __future__ import annotations

import pytest

from pandoscope.org.account import (
    Acting,
    acting,
    choose,
    first_line,
    one_line,
    require_owner,
    require_scopes,
)

from .orgfake import OrgForge

HELD = [("principal", True), ("someone", False)]


def test_the_given_login_acts_when_gh_holds_it() -> None:
    assert choose("someone", HELD, None) == "someone"


def test_a_login_gh_does_not_hold_is_refused() -> None:
    with pytest.raises(ValueError, match="--as nobody refused: gh holds no account"):
        choose("nobody", HELD, None)


def test_gh_s_only_account_acts_without_a_question() -> None:
    assert choose(None, [("principal", True)], None) == "principal"


def test_several_accounts_are_asked_for_at_a_terminal(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert choose(None, HELD, lambda prompt: "2") == "someone"
    assert choose(None, HELD, lambda prompt: "principal") == "principal"
    assert "1. principal (active)" in capsys.readouterr().out


def test_several_accounts_without_a_terminal_are_refused_naming_as() -> None:
    with pytest.raises(
        ValueError, match="no terminal to ask which one acts: pass --as"
    ):
        choose(None, HELD, None)


def test_an_answer_that_names_no_account_is_refused() -> None:
    with pytest.raises(ValueError, match="names none of gh's accounts"):
        choose(None, HELD, lambda prompt: "7")


def test_the_active_account_acts_through_gh_as_it_is() -> None:
    forge = OrgForge()

    found = acting(None, run=forge, ask=None)

    assert found == Acting("principal", forge, {})


def test_another_account_acts_with_its_token() -> None:
    forge = OrgForge()
    forge.accounts = [("someone", True), ("principal", False)]

    found = acting("principal", run=forge, ask=None, as_token=lambda token: forge)

    assert found.env == {"GH_TOKEN": "token-of-principal"}
    assert (
        "gh",
        "auth",
        "token",
        "--hostname",
        "github.com",
        "--user",
        "principal",
    ) in (forge.calls)


def test_a_token_that_acts_as_someone_else_is_refused() -> None:
    forge = OrgForge()
    forge.accounts = [("someone", True)]

    with pytest.raises(ValueError, match="gh's token for someone acts as principal"):
        acting(None, run=forge, ask=None)


def test_a_member_who_is_no_owner_is_refused() -> None:
    forge = OrgForge()
    forge.members["principal"] = "member"

    with pytest.raises(ValueError, match="principal is not an owner of o"):
        require_owner("o", Acting("principal", forge), "status org")


def test_a_broader_scope_counts_and_a_token_without_scopes_is_not_refused() -> None:
    forge = OrgForge()
    forge.scopes = ["repo", "admin:org"]
    require_scopes(Acting("principal", forge), ("repo", "read:org"), "init org")
    forge.scopes = None
    require_scopes(Acting("principal", forge), ("admin:org",), "status org")


def test_the_first_line_names_both_accounts() -> None:
    line = first_line(Acting("principal", OrgForge()), "helper-bot")

    assert line == (
        "acting as principal (gh); commits carry helper-bot, the org file's agent"
    )


def test_a_failed_call_is_one_line_with_the_forge_s_answer_and_the_remedy() -> None:
    error = RuntimeError(
        "command failed (exit 1) in cwd=None: gh api orgs/o/actions/variables"
        "\nstderr: Must have admin rights (HTTP 403)"
    )

    assert one_line(error, "act as an owner of o") == (
        "gh api orgs/o/actions/variables was refused: Must have admin rights"
        " (HTTP 403); act as an owner of o"
    )


def test_an_offline_forge_is_one_error_line() -> None:
    forge = OrgForge()
    forge.offline = True

    with pytest.raises(RuntimeError) as error:
        acting(None, run=forge, ask=None)

    assert "\n" not in str(error.value)
