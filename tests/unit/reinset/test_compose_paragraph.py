"""The composer puts the paragraph a skill brings into the role (pandoscope#167)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from pandoscope.reinset.compose import compose

from .conftest import ENV_RUN7_FIRED, TURN_END
from .test_compose import (
    IMPLEMENT_FIRE,
    IMPLEMENT_NAME,
    IMPLEMENTER_ORDER,
    _bundles,
    write_pass_and_order,
)


@pytest.mark.xfail(strict=True)
def test_the_composed_role_carries_the_paragraph_its_skill_brings_and_names_it(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    # pandoscope#167: the composer reads the paragraph from the skill's source.
    _bundles(session_root)
    write_pass_and_order(session_root, IMPLEMENTER_ORDER, IMPLEMENT_NAME)
    result = compose(
        {**ENV_RUN7_FIRED, **IMPLEMENT_FIRE}, session_root, home, path_dirs
    )
    assert result.errors == []
    source = session_root / "skills/original/thread-ledger/role-paragraph.md"
    assert (
        result.render_text.count(f"<!-- from the thread-ledger skill: {source} -->")
        == 1
    )
    assert " ".join(result.render_text.split()).count(TURN_END) == 1
    assert "{paragraph:" not in result.render_text


@pytest.mark.xfail(strict=True)
def test_a_skill_that_leaves_the_slot_empty_is_a_composer_error(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    _bundles(session_root)
    (session_root / "skills/original/thread-ledger/role-paragraph.md").unlink()
    write_pass_and_order(session_root, IMPLEMENTER_ORDER, IMPLEMENT_NAME)
    result = compose(
        {**ENV_RUN7_FIRED, **IMPLEMENT_FIRE}, session_root, home, path_dirs
    )
    assert result.role is None
    assert any("'thread-ledger' brings no paragraph" in e for e in result.errors)
    assert "COMPOSER ERROR" in result.render_text


@pytest.mark.xfail(strict=True)
def test_a_profile_that_repeats_its_skill_s_paragraph_is_a_composer_error(
    session_root: Path, home: Path, path_dirs: list[Path]
) -> None:
    # pandoscope#167: meta's profile replaces the shipped one whole,
    # and it may not carry the paragraph either.
    _bundles(session_root)
    override = session_root / "meta" / "reinset" / "profiles" / "implementer.yml"
    override.parent.mkdir(parents=True)
    override.write_text(
        yaml.safe_dump(
            {
                "role": "implementer",
                "stores": {"required": [], "optional": []},
                "subagents": [],
                "skills": ["thread-ledger"],
                "prose": f"Ship.\n\n{TURN_END}\n",
            }
        )
    )
    write_pass_and_order(session_root, IMPLEMENTER_ORDER, IMPLEMENT_NAME)
    result = compose(
        {**ENV_RUN7_FIRED, **IMPLEMENT_FIRE}, session_root, home, path_dirs
    )
    assert result.role is None
    assert any(
        str(override) in e and "repeats" in e and "thread-ledger" in e
        for e in result.errors
    ), result.errors
