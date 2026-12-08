"""
The CLI module stays within the file-length caps (pandoscope#120).

The `file-length` hook of `.pre-commit-config.yaml` caps a Python file
at 500 code lines and 10000 estimated tokens. `src/pandoscope/cli.py`
has no entry in `.file-length-allowlist`, so it has to pass them.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = "src/pandoscope/cli.py"


def test_cli_module_passes_the_file_length_hook() -> None:
    """The hook's own check, run as the hook runs it, passes the CLI module."""
    run = subprocess.run(  # noqa: S603 - the test's own interpreter
        [sys.executable, "scripts/check_file_length.py", "--max-tokens", "10000", CLI],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
