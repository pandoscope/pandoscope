"""The composer and an input that it cannot read (pandoscope#210)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.reinset.compose import Composition, compose

from .conftest import (
    ENV_RUN7_FIRED,
    fire,
    place_on_order_branch,
    write_waybill_order,
)

NAME = "review_spec-fidelity_sonnet_aet262_1"


def assert_composer_error(result: Composition, path: Path, said: str) -> None:
    """``result`` holds no role and one composer error with ``path`` and ``said``."""
    assert result.role is None
    (error,) = result.errors
    assert str(path) in error
    assert said in error
    # The quoted reply is one line, so it must name the file and hold the reason.
    reply = next(
        line for line in result.render_text.splitlines() if line.startswith("> ")
    )
    assert str(path) in reply
    assert said in reply


@pytest.mark.parametrize(
    ("text", "said"),
    [
        pytest.param(
            "at: 2026-13-01\n", "month must be in 1..12", id="date-that-does-not-exist"
        ),
        pytest.param("a: !!int ''\n", "IndexError", id="empty-int"),
        pytest.param("a: !!bool x\n", "KeyError", id="word-that-is-no-bool"),
        pytest.param(
            "a: !!timestamp x\n", "AttributeError", id="word-that-is-no-timestamp"
        ),
    ],
)
def test_an_order_value_that_the_loader_cannot_build_is_a_composer_error(
    session_root: Path, home: Path, path_dirs: list[Path], text: str, said: str
) -> None:
    order = write_waybill_order(session_root, NAME, text)
    env = {**ENV_RUN7_FIRED, **fire(NAME)}
    result = compose(env, session_root, home, path_dirs)
    assert_composer_error(result, order, said)


def test_a_shortcode_map_that_is_not_utf8_is_a_composer_error(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    write_waybill_order(session_root, NAME, "id: a\n")
    shortcodes = session_root / "waybill" / "shortcodes.json"
    shortcodes.write_bytes(b'{"aet": "pandoscope/\xe9"}')
    place_on_order_branch(session_root, NAME)
    env = {**ENV_RUN7_FIRED, **fire(NAME)}
    result = compose(env, session_root, home, path_dirs)
    assert_composer_error(result, shortcodes, "can't decode byte 0xe9")


@pytest.mark.xfail(strict=True, reason="red: pandoscope#210")
@pytest.mark.parametrize(
    ("content", "said"),
    [
        pytest.param(b"a: [unclosed\n", "expected ',' or ']'", id="does-not-parse"),
        pytest.param(b"a: !!bool x\n", "KeyError", id="value-that-cannot-be-built"),
        pytest.param(b"a: \xe9\n", "can't decode byte 0xe9", id="not-utf8"),
    ],
)
def test_a_role_profile_that_is_not_yaml_is_a_composer_error(
    session_root: Path, home: Path, path_dirs: list[Path], content: bytes, said: str
) -> None:
    profile = session_root / "meta" / "reinset" / "profiles" / "implementer.yml"
    profile.parent.mkdir(parents=True)
    profile.write_bytes(content)
    env = {**ENV_RUN7_FIRED, "REINSET_ROLE": "implementer"}
    result = compose(env, session_root, home, path_dirs)
    assert_composer_error(result, profile, said)
