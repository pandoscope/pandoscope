"""
The repository's docs carry generated schema tables, and a hook checks them (#131).

`docs/orders.md` states the order schema's fields in a table that
`pandoscope schema table` writes from `src/pandoscope/reinset/schemas/order.json`.
The `schema-table` hook of `.pre-commit-config.local.yaml` runs
`pandoscope schema table --check` over the docs it names on every commit.
"""

import shlex
from pathlib import Path

import pytest
import yaml

from pandoscope.cli import main

ROOT = Path(__file__).resolve().parents[1]
ORDERS_PAGE = ROOT / "docs" / "orders.md"
ORDER_SCHEMA = "../src/pandoscope/reinset/schemas/order.json"


@pytest.mark.xfail(strict=True)
def test_the_order_table_in_orders_md_is_generated_and_current(
    capsys: pytest.CaptureFixture[str],
) -> None:
    lines = ORDERS_PAGE.read_text().splitlines()
    assert f"<!-- schema-table: {ORDER_SCHEMA} -->" in lines
    assert f"<!-- /schema-table: {ORDER_SCHEMA} -->" in lines
    assert main(["schema", "table", "--check", str(ORDERS_PAGE)]) == 0
    assert capsys.readouterr().out == f"{ORDERS_PAGE}: ok\n"


@pytest.mark.xfail(strict=True)
def test_a_prek_hook_checks_the_order_table() -> None:
    # The repo-hooks invariants (tests/test_repo_hooks.py, #87) hold for this
    # hook too: it runs once over the whole tree on every commit, so a schema
    # change alone, with no doc staged, still runs the check.
    config = yaml.safe_load((ROOT / ".pre-commit-config.local.yaml").read_text())
    hooks = {hook["id"]: hook for repo in config["repos"] for hook in repo["hooks"]}
    words = shlex.split(hooks["schema-table"]["entry"])
    command = ["uv", "run", "--locked", "pandoscope", "schema", "table", "--check"]
    assert words[: len(command)] == command
    assert "docs/orders.md" in words[len(command) :]
