"""The composer and an order file that it cannot read (pandoscope#203)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.reinset.compose import compose

from .conftest import (
    ENV_RUN7_FIRED,
    fire,
    place_on_order_branch,
    write_waybill_order,
)

NAME = "review_spec-fidelity_sonnet_aet262_1"


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("id: [unclosed\n", "expected ',' or ']'"),
        ("id: a\n\tpass: b\n", "cannot start any token"),
        ("id: \x00\n", "special characters are not allowed"),
        pytest.param(
            'id: "\\U00110000"\n', "chr() arg not in range", id="escape-past-unicode"
        ),
        pytest.param(
            "id: " + "[" * 1000, "maximum recursion depth", id="brackets-too-deep"
        ),
    ],
)
def test_an_order_that_is_not_yaml_is_a_composer_error(
    session_root: Path, home: Path, path_dirs: list[Path], text: str, said: str
) -> None:
    write_waybill_order(session_root, NAME, text)
    env = {**ENV_RUN7_FIRED, **fire(NAME)}
    result = compose(env, session_root, home, path_dirs)
    assert result.role is None
    (error,) = result.errors
    assert f"{NAME}.yml" in error
    assert said in error
    # The quoted reply is one line, so it must hold the parser's whole message.
    reply = next(
        line for line in result.render_text.splitlines() if line.startswith("> ")
    )
    assert f"{NAME}.yml" in reply
    assert said in reply


def test_an_order_that_is_not_utf8_is_a_composer_error(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    order = write_waybill_order(session_root, NAME, "")
    order.write_bytes(b"id: \xe9\n")
    place_on_order_branch(session_root, NAME)
    env = {**ENV_RUN7_FIRED, **fire(NAME)}
    result = compose(env, session_root, home, path_dirs)
    assert result.role is None
    (error,) = result.errors
    assert f"{NAME}.yml" in error
    assert "can't decode byte 0xe9" in error
    assert "COMPOSER ERROR" in result.render_text
