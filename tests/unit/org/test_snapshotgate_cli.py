"""``pandoscope status snapshot`` on the command line (#88)."""

from __future__ import annotations

import pytest

from pandoscope.org.snapshotgate import default_base


@pytest.mark.xfail(strict=True)
def test_the_base_defaults_to_the_branch_a_github_pull_request_merges_into() -> None:
    assert default_base({"GITHUB_BASE_REF": "main"}) == "origin/main"
    # GitHub Actions sets the variable empty outside a pull_request run.
    assert default_base({"GITHUB_BASE_REF": ""}) == "origin/HEAD"
    assert default_base({}) == "origin/HEAD"
