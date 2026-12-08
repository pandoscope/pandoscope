"""The reconcilers' contract: a meta checkout that narrows a run (#71)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from pandoscope.org.reconcile import require_narrowing


def fake_meta(root: Path) -> Path:
    scripts = root / "meta" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "repo-settings.conf").write_text(
        'ORG="pandoscope"\nSETTINGS=(\n    "has_wiki|false|all"\n)\n'
    )
    (scripts / "repo-rulesets.conf").write_text(
        'ORG="pandoscope"\nRULESETS=(\n    "p.json|except:session-memory,waybill"\n)\n'
    )
    (scripts / "repo-collaborators.conf").write_text('ORG="pandoscope"\n')
    for name in ("settings", "rulesets", "collaborators"):
        (scripts / f"sync-gh-repo-{name}.sh").write_text("#!/usr/bin/env bash\n")
    (scripts / "sync-gh-actions-credentials.sh").write_text("#!/usr/bin/env bash\n")
    return root / "meta"


class FakeExec:
    def __init__(self, codes: dict[str, int] | None = None, out: str = "") -> None:
        self.calls: list[tuple[list[str], dict[str, str]]] = []
        self.codes = codes or {}
        self.out = out

    def __call__(self, cmd: list[str], env: dict[str, str]) -> tuple[int, str]:
        self.calls.append((cmd, env))
        script = Path(cmd[1]).name
        return self.codes.get(script, 0), self.out

    def scripts(self) -> list[str]:
        return [
            Path(cmd[1]).name + "".join(" " + a for a in cmd[2:])
            for cmd, _ in self.calls
        ]


SCOPE_SH = 'sync_repos_scope() { echo "${SYNC_REPOS:-all}"; }\n'
CONTRACT = "SYNC_REPOS_CONTRACT=2\n"


def narrowing_meta(root: Path) -> Path:
    """A fake meta that declares the SYNC_REPOS contract (meta#212)."""
    meta = fake_meta(root)
    (meta / "scripts" / "lib").mkdir()
    (meta / "scripts" / "lib" / "scope.sh").write_text(CONTRACT + SCOPE_SH)
    return meta


def test_a_meta_with_sync_repos_support_passes_the_guard(tmp_path: Path) -> None:
    require_narrowing(narrowing_meta(tmp_path))


@pytest.mark.parametrize(
    ("break_it", "named"),
    [
        (lambda meta: (meta / "scripts" / "lib" / "scope.sh").unlink(), "scope.sh"),
        (
            lambda meta: (meta / "scripts" / "lib" / "scope.sh").write_text(
                "scope_valid() { :; }\n"
            ),
            "SYNC_REPOS_CONTRACT=2",
        ),
    ],
)
def test_the_guard_names_what_the_meta_checkout_lacks(
    tmp_path: Path, break_it: Callable[[Path], object], named: str
) -> None:
    meta = narrowing_meta(tmp_path)
    break_it(meta)
    with pytest.raises(ValueError, match=named):
        require_narrowing(meta)


@pytest.mark.parametrize(
    "scope",
    [
        SCOPE_SH,
        f"# {CONTRACT}{SCOPE_SH}",
        f"  {CONTRACT}{SCOPE_SH}",
        f"SYNC_REPOS_CONTRACT=1\n{SCOPE_SH}",
        f"SYNC_REPOS_CONTRACT=20\n{SCOPE_SH}",
    ],
)
def test_a_meta_that_does_not_declare_the_contract_is_refused_naming_it(
    tmp_path: Path, scope: str
) -> None:
    """
    A name in a comment, or a half-built meta#212, proves no narrowing.

    A meta at the first contract prints no UNREAD lines (finding 5 of the
    trial of #86, meta#223), so it is refused too.
    """
    meta = narrowing_meta(tmp_path)
    (meta / "scripts" / "lib" / "scope.sh").write_text(scope)
    with pytest.raises(ValueError, match="SYNC_REPOS_CONTRACT=2"):
        require_narrowing(meta)


def test_the_contract_line_is_what_the_guard_accepts(tmp_path: Path) -> None:
    meta = fake_meta(tmp_path)
    (meta / "scripts" / "lib").mkdir()
    scope = meta / "scripts" / "lib" / "scope.sh"
    scope.write_text(f"#!/usr/bin/env bash\n{CONTRACT}")
    require_narrowing(meta)
