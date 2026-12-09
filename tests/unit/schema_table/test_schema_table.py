"""`pandoscope schema table` writes and checks a schema's tables in a doc (#131)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pandoscope.cli import main

SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["name", "checkouts"],
    "properties": {
        "name": {"type": "string", "description": "the thing's name"},
        "note": {"type": "string", "description": "a note | with a pipe"},
        "checkouts": {
            "type": "array",
            "items": {"$ref": "#/$defs/checkout"},
            "description": "each checkout",
        },
        "owner": {"$ref": "#/$defs/owner"},
    },
    "$defs": {
        "checkout": {
            "type": "object",
            "required": ["commit"],
            "properties": {
                "repository": {"type": "string", "description": "as `owner/repo`"},
                "commit": {"type": "string", "description": "the commit"},
            },
        },
        "owner": {
            "type": "object",
            "description": "who owns the thing",
            "properties": {"login": {"type": "string", "description": "the login"}},
        },
    },
}

BEFORE = "# The thing\n\nProse before.\n\n## Its fields\n\n"
BEGIN = "<!-- schema-table: schemas/thing.json -->\n"
END = "<!-- /schema-table: schemas/thing.json -->\n"
AFTER = "\nProse after.\n"


def write_schema(tmp_path: Path, schema: dict[str, Any]) -> Path:
    """Write ``schema`` as ``schemas/thing.json`` below ``tmp_path``."""
    path = tmp_path / "schemas" / "thing.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(schema, indent=2))
    return path


def write_doc(tmp_path: Path, text: str = BEFORE + BEGIN + END + AFTER) -> Path:
    """Write a doc beside ``schemas/`` and return its path."""
    path = tmp_path / "thing.md"
    path.write_text(text)
    return path


def table(doc: Path) -> list[str]:
    """Return the lines between the doc's markers."""
    lines = doc.read_text().splitlines()
    return lines[lines.index(BEGIN.strip()) + 1 : lines.index(END.strip())]


@pytest.mark.xfail(strict=True)
def test_a_marker_pair_gets_one_row_per_field(tmp_path: Path) -> None:
    write_schema(tmp_path, SCHEMA)
    doc = write_doc(tmp_path)
    assert main(["schema", "table", str(doc)]) == 0
    lines = table(doc)
    assert "| Field | Required | Description |" in lines
    assert "| `name` | yes | the thing's name |" in lines
    assert "| `note` | no | a note \\| with a pipe |" in lines
    text = doc.read_text()
    assert text.startswith(BEFORE + BEGIN)
    assert text.endswith(END + AFTER)


@pytest.mark.xfail(strict=True)
def test_a_second_run_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_schema(tmp_path, SCHEMA)
    doc = write_doc(tmp_path)
    assert main(["schema", "table", str(doc)]) == 0
    first = doc.read_text()
    capsys.readouterr()
    assert main(["schema", "table", str(doc)]) == 0
    assert doc.read_text() == first
    assert capsys.readouterr().out == f"{doc}: ok\n"


@pytest.mark.xfail(strict=True)
def test_a_nested_object_gets_a_table_of_its_own_linked_from_its_parent_row(
    tmp_path: Path,
) -> None:
    write_schema(tmp_path, SCHEMA)
    doc = write_doc(tmp_path)
    assert main(["schema", "table", str(doc)]) == 0
    lines = table(doc)
    # The doc's own heading above the markers is `##`, so a nested table's is `###`.
    assert "### `checkouts` in `thing.json`" in lines
    assert "| [`checkouts`](#checkouts-in-thingjson) | yes | each checkout |" in lines
    assert "| `commit` | yes | the commit |" in lines
    assert "| `repository` | no | as `owner/repo` |" in lines
    # A `$ref` without a description of its own takes the target's.
    assert "| [`owner`](#owner-in-thingjson) | no | who owns the thing |" in lines
    assert "### `owner` in `thing.json`" in lines
    assert "| `login` | no | the login |" in lines
    assert not [line for line in lines if "checkouts." in line]
    # The parent's table comes first, each nested table after it.
    assert lines.index("| `name` | yes | the thing's name |") < lines.index(
        "### `checkouts` in `thing.json`"
    )


@pytest.mark.xfail(strict=True)
def test_a_nested_object_inside_a_nested_object_gets_a_table_too(
    tmp_path: Path,
) -> None:
    schema = json.loads(json.dumps(SCHEMA))
    login = {"type": "object", "properties": {"id": {"description": "its id"}}}
    login["description"] = "the login"
    schema["$defs"]["owner"]["properties"]["login"] = login
    write_schema(tmp_path, schema)
    doc = write_doc(tmp_path)
    assert main(["schema", "table", str(doc)]) == 0
    lines = table(doc)
    assert "| [`login`](#ownerlogin-in-thingjson) | no | the login |" in lines
    assert "### `owner.login` in `thing.json`" in lines
    assert "| `id` | no | its id |" in lines


@pytest.mark.xfail(strict=True)
def test_a_ref_into_a_sibling_schema_resolves_against_that_file(
    tmp_path: Path,
) -> None:
    schema = json.loads(json.dumps(SCHEMA))
    schema["properties"]["kind"] = {"$ref": "other.json#/properties/kind"}
    write_schema(tmp_path, schema)
    other = {"properties": {"kind": {"enum": ["a"], "description": "the kind"}}}
    (tmp_path / "schemas" / "other.json").write_text(json.dumps(other))
    doc = write_doc(tmp_path)
    assert main(["schema", "table", str(doc)]) == 0
    assert "| `kind` | no | the kind |" in table(doc)


@pytest.mark.xfail(strict=True)
def test_check_fails_on_a_changed_description_naming_the_doc_and_the_schema(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    schema_path = write_schema(tmp_path, SCHEMA)
    doc = write_doc(tmp_path)
    assert main(["schema", "table", str(doc)]) == 0
    written = doc.read_text()
    changed = json.loads(json.dumps(SCHEMA))
    changed["$defs"]["checkout"]["properties"]["commit"]["description"] = "a sha"
    schema_path.write_text(json.dumps(changed))
    capsys.readouterr()
    assert main(["schema", "table", "--check", str(doc)]) == 1
    out = capsys.readouterr().out
    assert str(doc) in out
    assert "schemas/thing.json" in out
    assert doc.read_text() == written


@pytest.mark.xfail(strict=True)
def test_check_passes_on_a_doc_whose_tables_are_current(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_schema(tmp_path, SCHEMA)
    doc = write_doc(tmp_path)
    assert main(["schema", "table", str(doc)]) == 0
    written = doc.read_text()
    capsys.readouterr()
    assert main(["schema", "table", "--check", str(doc)]) == 0
    assert capsys.readouterr().out == f"{doc}: ok\n"
    assert doc.read_text() == written


@pytest.mark.xfail(strict=True)
def test_check_fails_on_a_doc_never_written(tmp_path: Path) -> None:
    write_schema(tmp_path, SCHEMA)
    doc = write_doc(tmp_path)
    assert main(["schema", "table", "--check", str(doc)]) == 1
    assert doc.read_text() == BEFORE + BEGIN + END + AFTER


@pytest.mark.xfail(strict=True)
def test_a_marker_naming_a_missing_schema_fails_naming_its_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = "# The thing\n\n<!-- schema-table: missing.json -->\n"
    doc = write_doc(tmp_path, text + "<!-- /schema-table: missing.json -->\n")
    assert main(["schema", "table", str(doc)]) == 2
    out = capsys.readouterr().out
    assert f"{doc}:3:" in out
    assert "missing.json" in out
    assert doc.read_text() == text + "<!-- /schema-table: missing.json -->\n"


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize(
    ("text", "line"),
    [
        (BEFORE + BEGIN + AFTER, 7),  # no end marker
        (BEFORE + END + AFTER, 7),  # no begin marker
        (BEFORE + BEGIN + BEGIN + END + AFTER, 8),  # a pair inside a pair
        (BEFORE + BEGIN + "<!-- /schema-table: other.json -->\n", 8),
    ],
)
def test_an_unpaired_marker_fails_naming_its_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, line: int
) -> None:
    write_schema(tmp_path, SCHEMA)
    doc = write_doc(tmp_path, text)
    assert main(["schema", "table", str(doc)]) == 2
    assert f"{doc}:{line}:" in capsys.readouterr().out
    assert doc.read_text() == text


@pytest.mark.xfail(strict=True)
def test_a_field_without_a_description_fails_naming_the_schema_and_the_field(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    schema = json.loads(json.dumps(SCHEMA))
    del schema["$defs"]["checkout"]["properties"]["commit"]["description"]
    write_schema(tmp_path, schema)
    doc = write_doc(tmp_path)
    assert main(["schema", "table", str(doc)]) == 2
    out = capsys.readouterr().out
    assert "thing.json" in out
    assert "checkouts.commit" in out


@pytest.mark.xfail(strict=True)
def test_a_ref_to_nothing_fails_naming_the_ref(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    schema = json.loads(json.dumps(SCHEMA))
    schema["properties"]["owner"] = {"$ref": "#/$defs/nobody"}
    write_schema(tmp_path, schema)
    doc = write_doc(tmp_path)
    assert main(["schema", "table", str(doc)]) == 2
    assert "#/$defs/nobody" in capsys.readouterr().out


@pytest.mark.xfail(strict=True)
def test_markers_inside_a_code_fence_are_text(tmp_path: Path) -> None:
    write_schema(tmp_path, SCHEMA)
    text = BEFORE + "```markdown\n" + BEGIN + "```\n" + AFTER
    doc = write_doc(tmp_path, text)
    assert main(["schema", "table", str(doc)]) == 0
    assert doc.read_text() == text


@pytest.mark.xfail(strict=True)
def test_a_doc_without_a_heading_gets_nested_headings_of_level_two(
    tmp_path: Path,
) -> None:
    write_schema(tmp_path, SCHEMA)
    doc = write_doc(tmp_path, BEGIN + END)
    assert main(["schema", "table", str(doc)]) == 0
    assert "## `checkouts` in `thing.json`" in table(doc)


@pytest.mark.xfail(strict=True)
def test_the_table_declares_its_source_and_how_to_update_it(tmp_path: Path) -> None:
    write_schema(tmp_path, SCHEMA)
    doc = write_doc(tmp_path)
    assert main(["schema", "table", str(doc)]) == 0
    note = [line for line in table(doc) if line.startswith("<!--")]
    assert len(note) == 1
    assert "pandoscope schema table" in note[0]
