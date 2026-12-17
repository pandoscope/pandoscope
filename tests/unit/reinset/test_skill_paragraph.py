from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.reinset.profiles import Profile
from pandoscope.reinset.skill_paragraph import (
    PARAGRAPH_FILE,
    SkillParagraph,
    SkillParagraphError,
    bundle_paragraphs,
    place_paragraphs,
    read_paragraph,
)

from .conftest import git
from .test_clone_head import seeded_clone

PARAGRAPH = "Run the check.\nSay what it found."


def skill_dir(tmp_path: Path, name: str, content: str | None = None) -> Path:
    """A skill folder named ``name``; with ``content``, its paragraph file."""
    folder = tmp_path / name
    folder.mkdir()
    (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
    if content is not None:
        (folder / PARAGRAPH_FILE).write_text(content)
    return folder


def profile(role: str, prose: str | None, skills: list[str]) -> Profile:
    data: dict[str, object] = {"role": role, "skills": skills}
    if prose is not None:
        data["prose"] = prose
    return Profile(role, "pandoscope", Path(f"{role}.yml"), data)


def paragraph(
    skill: str = "ledger", text: str = PARAGRAPH, path: Path | None = None
) -> SkillParagraph:
    return SkillParagraph(
        skill, path or Path(f"/skills/{skill}/{PARAGRAPH_FILE}"), text, ()
    )


def note(skill: str = "ledger") -> str:
    return f"<!-- from the {skill} skill: /skills/{skill}/{PARAGRAPH_FILE} -->"


def test_a_skill_without_the_file_brings_no_paragraph(tmp_path: Path) -> None:
    assert read_paragraph("plain", skill_dir(tmp_path, "plain")) is None


def test_the_body_is_the_paragraph_and_the_front_matter_names_the_except_roles(
    tmp_path: Path,
) -> None:
    folder = skill_dir(
        tmp_path,
        "ledger",
        "---\n# why\nexcept_roles: [reviewer, probe]\n---\n\nRun the check.\n"
        "Say what it found.\n\n",
    )
    assert read_paragraph("ledger", folder) == SkillParagraph(
        "ledger", folder / PARAGRAPH_FILE, PARAGRAPH, ("reviewer", "probe")
    )


def test_a_title_names_the_paragraph_and_stays_out_of_it(tmp_path: Path) -> None:
    # markdownlint takes a front matter title for the file's first heading.
    folder = skill_dir(
        tmp_path, "ledger", f"---\ntitle: The turn's end\n---\n\n{PARAGRAPH}\n"
    )
    found = read_paragraph("ledger", folder)
    assert found is not None
    assert found.text == PARAGRAPH
    assert "turn's end" not in found.text


def test_a_file_without_front_matter_is_all_paragraph_for_every_role(
    tmp_path: Path,
) -> None:
    folder = skill_dir(tmp_path, "ledger", f"{PARAGRAPH}\n")
    found = read_paragraph("ledger", folder)
    assert found is not None
    assert found.text == PARAGRAPH
    assert found.except_roles == ()


@pytest.mark.parametrize(
    ("content", "complaint"),
    [
        ("---\nexcept_roles: [reviewer]\n---\n\n", "no paragraph"),
        ("", "no paragraph"),
        ("---\nexcept_roles: reviewer\n---\nText.\n", "except_roles"),
        ("---\nexcept_roles: [1]\n---\nText.\n", "except_roles"),
        ("---\nroles: [reviewer]\n---\nText.\n", "'roles'"),
        ("---\n- a list\n---\nText.\n", "not a mapping"),
        ("---\nexcept_roles: []\nText.\n", "front matter"),
        ("Text.\n\nA second paragraph.\n", "one paragraph"),
    ],
)
def test_a_paragraph_file_off_its_format_raises_with_its_path(
    tmp_path: Path, content: str, complaint: str
) -> None:
    folder = skill_dir(tmp_path, "ledger", content)
    with pytest.raises(SkillParagraphError, match=complaint) as raised:
        read_paragraph("ledger", folder)
    assert str(folder / PARAGRAPH_FILE) in str(raised.value)


def test_the_bundle_brings_its_paragraphs_in_skill_order_except_for_excepted_roles(
    tmp_path: Path,
) -> None:
    sources = {
        "first": skill_dir(tmp_path, "first", "First.\n"),
        "plain": skill_dir(tmp_path, "plain"),
        "second": skill_dir(tmp_path, "second", "---\nexcept_roles: [rev]\n---\n2.\n"),
    }
    names = ["second", "plain", "first"]
    found = bundle_paragraphs(profile("impl", None, names), sources)
    assert [(p.skill, p.text) for p in found] == [("second", "2."), ("first", "First.")]
    found = bundle_paragraphs(profile("rev", None, names), sources)
    assert [p.skill for p in found] == ["first"]


def test_a_bundle_skill_without_a_source_raises(tmp_path: Path) -> None:
    with pytest.raises(SkillParagraphError, match="'gone'"):
        bundle_paragraphs(profile("impl", None, ["gone"]), {})


def test_without_a_slot_the_paragraph_follows_the_prose_under_its_note() -> None:
    placed = place_paragraphs(profile("orch", "Rule one.\n", []), [paragraph()], {})
    assert placed.data["prose"] == f"Rule one.\n\n{note()}\n{PARAGRAPH}\n"


def test_a_profile_without_prose_gets_the_paragraph_as_its_prose() -> None:
    placed = place_paragraphs(profile("orch", None, []), [paragraph()], {})
    assert placed.data["prose"] == f"{note()}\n{PARAGRAPH}\n"


def test_the_slot_takes_the_paragraph_at_its_own_indent() -> None:
    prose = "- Report.\n  {paragraph: ledger}\n  Then stop.\n- Next.\n"
    placed = place_paragraphs(profile("impl", prose, []), [paragraph()], {})
    assert placed.data["prose"] == (
        f"- Report.\n  {note()}\n  Run the check.\n  Say what it found.\n"
        "  Then stop.\n- Next.\n"
    )


def test_placing_keeps_everything_but_the_prose() -> None:
    before = profile("impl", "{paragraph: ledger}\n", ["ledger"])
    placed = place_paragraphs(before, [paragraph()], {})
    assert placed.role == before.role
    assert placed.layer == before.layer
    assert placed.path == before.path
    assert {k: v for k, v in placed.data.items() if k != "prose"} == {
        k: v for k, v in before.data.items() if k != "prose"
    }
    assert before.data["prose"] == "{paragraph: ledger}\n"


def test_without_paragraphs_the_profile_is_unchanged() -> None:
    before = profile("probe", "Measure.\n", [])
    assert place_paragraphs(before, [], {}) == before


def test_a_profile_that_repeats_a_paragraph_a_skill_brings_raises() -> None:
    # pandoscope#167: the paragraph has one home, the skill.
    # The words count, not where the lines break.
    prose = "Rule one.\n\nRun the check.  Say\nwhat it found.\n"
    with pytest.raises(SkillParagraphError, match="repeats") as raised:
        place_paragraphs(profile("orch", prose, []), [paragraph()], {})
    assert "ledger" in str(raised.value)
    assert "orch.yml" in str(raised.value)


@pytest.mark.parametrize(
    ("prose", "complaint"),
    [
        ("{paragraph: other}\n", "'other' brings no paragraph"),
        ("{paragraph: ledger}\n\n{paragraph: ledger}\n", "twice"),
    ],
)
def test_a_slot_without_one_paragraph_to_take_raises(
    prose: str, complaint: str
) -> None:
    with pytest.raises(SkillParagraphError, match=complaint) as raised:
        place_paragraphs(profile("impl", prose, []), [paragraph()], {})
    assert "impl.yml" in str(raised.value)


def test_a_slot_whose_folder_holds_no_paragraph_file_names_folder_commit_and_step(
    tmp_path: Path,
) -> None:
    # pandoscope#172: the composer read a stale skills clone, and said only the profile.
    clone = seeded_clone(tmp_path / "skills")
    source = clone / "skill"
    with pytest.raises(SkillParagraphError) as raised:
        place_paragraphs(
            profile("orch", "{paragraph: skill}\n", ["skill"]), [], {"skill": source}
        )
    message = str(raised.value)
    assert "orch.yml" in message
    assert f"the skill folder {source} holds no {PARAGRAPH_FILE}" in message
    commit = git(clone, "rev-parse", "--short", "HEAD")
    assert f"its clone {clone} has the commit {commit} checked out" in message
    assert "; bring that clone up to date, then declare the role again" in message


def test_a_slot_whose_paragraph_excepts_the_role_names_the_file_and_the_role(
    tmp_path: Path,
) -> None:
    clone = seeded_clone(tmp_path / "skills")
    source = clone / "skill"
    (source / PARAGRAPH_FILE).write_text(
        f"---\nexcept_roles: [orch]\n---\n{PARAGRAPH}\n"
    )
    with pytest.raises(SkillParagraphError) as raised:
        place_paragraphs(
            profile("orch", "{paragraph: skill}\n", ["skill"]), [], {"skill": source}
        )
    message = str(raised.value)
    assert f"the skill folder {source}" in message
    assert (
        f"the front matter of {source / PARAGRAPH_FILE} excepts the role 'orch'"
        in message
    )
    commit = git(clone, "rev-parse", "--short", "HEAD")
    assert f"its clone {clone} has the commit {commit} checked out" in message
    assert "; bring that clone up to date, then declare the role again" in message


def test_a_slot_whose_folder_is_in_no_clone_says_so_with_what_git_said(
    tmp_path: Path,
) -> None:
    source = skill_dir(tmp_path, "skill")
    with pytest.raises(SkillParagraphError) as raised:
        place_paragraphs(
            profile("orch", "{paragraph: skill}\n", ["skill"]), [], {"skill": source}
        )
    message = str(raised.value)
    assert f"the skill folder {source} holds no {PARAGRAPH_FILE}" in message
    assert f"{source} is in no git clone" in message
    assert "not a git repository" in message
    assert "; bring that folder up to date, then declare the role again" in message


def test_a_slot_whose_clone_has_no_commit_names_the_clone_and_what_git_said(
    tmp_path: Path,
) -> None:
    # Finding 1 of review_spec-fidelity_sonnet_pando173_1: a folder in a clone
    # whose commit git could not read was said to be in no clone.
    clone = tmp_path / "skills"
    source = clone / "skill"
    source.mkdir(parents=True)
    git(clone, "init", "-q", "-b", "main")
    with pytest.raises(SkillParagraphError) as raised:
        place_paragraphs(
            profile("orch", "{paragraph: skill}\n", ["skill"]), [], {"skill": source}
        )
    message = str(raised.value)
    assert f"the skill folder {source} holds no {PARAGRAPH_FILE}" in message
    assert f"its clone {clone} has no commit git can name (" in message
    assert "is in no git clone" not in message
    assert "; bring that clone up to date, then declare the role again" in message


def test_a_slot_whose_skill_the_profile_does_not_list_names_cause_and_step() -> None:
    # Finding 0 of review_spec-fidelity_sonnet_pando173_3: the error said only
    # that the skill brings no paragraph, with no cause and no next step.
    with pytest.raises(SkillParagraphError) as raised:
        place_paragraphs(profile("orch", "{paragraph: skill}\n", ["other"]), [], {})
    message = str(raised.value)
    assert "orch.yml" in message
    assert "the profile does not list the skill 'skill'" in message
    assert "add 'skill' to the profile's skills, or remove the slot" in message


def test_a_slot_whose_listed_skill_has_no_source_says_so() -> None:
    with pytest.raises(SkillParagraphError) as raised:
        place_paragraphs(profile("orch", "{paragraph: skill}\n", ["skill"]), [], {})
    message = str(raised.value)
    assert "orch.yml" in message
    assert "the skill 'skill' of the profile has no source" in message
    assert "does not list" not in message
