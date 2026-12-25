"""The composer and an order file that it cannot read (pandoscope#203)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.reinset.compose import compose

from .conftest import ENV_RUN7_FIRED, fire, write_waybill_order

NAME = "review_spec-fidelity_sonnet_aet262_1"


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("id: [unclosed\n", "expected ',' or ']'"),
        ("id: a\n\tpass: b\n", "cannot start any token"),
        ("id: \x00\n", "special characters are not allowed"),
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
