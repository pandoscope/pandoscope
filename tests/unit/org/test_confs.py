from __future__ import annotations

import pytest

from pandoscope.org.confs import (
    retarget,
    retarget_excepts,
)
from pandoscope.org.plan import Repo

PLAN = [
    Repo("meta", "m", {"agentic_subtemplate": "template"}),
    Repo("my-app", "s", {"agentic_subtemplate": "template"}),
    Repo(
        "session-memory",
        "s",
        {"agentic_subtemplate": "session-memory"},
        direct_pushes=True,
    ),
    Repo("waybill", "w", direct_pushes=True),
]

META_RULESETS = """\
# comment naming pandoscope stays
ORG="pandoscope"

RULESETS=(
    "verified-signatures.json|all"
    "protect-main.json|except:session-memory,waybill"
    "require-ci-ok.json|except:session-memory,waybill"
)
"""


def test_retarget_rewrites_only_the_org_line() -> None:
    out = retarget(META_RULESETS, "my-org")
    assert 'ORG="my-org"' in out
    assert 'ORG="pandoscope"' not in out
    assert "# comment naming pandoscope stays" in out


def test_retarget_refuses_a_conf_without_an_org_line() -> None:
    with pytest.raises(ValueError, match="ORG="):
        retarget("RULESETS=()\n", "o")


def test_retarget_excepts_names_the_plans_direct_push_repos() -> None:
    out = retarget_excepts(META_RULESETS, ["session-memory", "waybill", "ledger"])
    assert '"protect-main.json|except:session-memory,waybill,ledger"' in out
    assert '"require-ci-ok.json|except:session-memory,waybill,ledger"' in out
    assert '"verified-signatures.json|all"' in out


def test_retarget_excepts_without_direct_push_repos_widens_to_all() -> None:
    out = retarget_excepts(META_RULESETS, [])
    assert '"protect-main.json|all"' in out
