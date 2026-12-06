from __future__ import annotations

from pathlib import Path

import pytest

from pandoscope.org.plan import Repo, default_plan
from pandoscope.org.planfile import read_plan, render_plan

TWO_PROJECTS = """\
org: o
approvers: [human]
repos:
  - name: meta
    title: Meta
    kind: docs
    purpose: Org-level docs.
  - name: app
    kind: code
    purpose: The app.
  - name: helper
    kind: code
    purpose: The helper.
"""


def plan_file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "org.yml"
    path.write_text(text)
    return path


def by_name(plan: list[Repo]) -> dict[str, Repo]:
    return {repo.name: repo for repo in plan}


def test_every_code_and_docs_entry_becomes_a_stamped_repo_of_the_org(
    tmp_path: Path,
) -> None:
    repos = by_name(read_plan(plan_file(tmp_path, TWO_PROJECTS), "o"))
    assert list(repos) == ["meta", "app", "helper"]
    assert repos["meta"].answers["agentic_project_kind"] == "docs"
    assert repos["meta"].answers["agentic_project_name"] == "Meta"
    assert repos["helper"].answers["agentic_project_kind"] == "code"
    assert repos["helper"].answers["agentic_project_slug"] == "helper"
    assert repos["helper"].answers["agentic_project_description"] == "The helper."
    assert repos["helper"].answers["agentic_repo_owner"] == "o"
    assert repos["helper"].answers["agentic_merge_approvers"] == "human"
    assert repos["helper"].purpose == "The helper."
    assert repos["helper"].private


STORES = """\
org: o
approvers: [human]
repos:
  - name: pando-session-memory
    kind: store
    store: session-memory
    purpose: Session store.
    direct_pushes: true
  - name: pando-decision-memory
    kind: store
    store: decision-memory
    purpose: Decision store.
"""


def test_a_store_entry_is_stamped_from_its_store_subtemplate_under_its_own_name(
    tmp_path: Path,
) -> None:
    repos = by_name(read_plan(plan_file(tmp_path, STORES), "o"))
    session = repos["pando-session-memory"]
    decision = repos["pando-decision-memory"]
    assert session.answers["agentic_subtemplate"] == "session-memory"
    assert decision.answers["agentic_subtemplate"] == "decision-memory"
    assert "agentic_project_name" not in decision.answers
    assert decision.answers["agentic_merge_approvers"] == "human"


def test_a_direct_push_entry_takes_no_approval_answers(tmp_path: Path) -> None:
    session = by_name(read_plan(plan_file(tmp_path, STORES), "o"))[
        "pando-session-memory"
    ]
    assert session.direct_pushes
    assert "agentic_merge_approval_gate" not in session.answers


def test_a_plain_entry_is_created_but_not_stamped(tmp_path: Path) -> None:
    text = """\
org: o
approvers: [human]
repos:
  - name: pando-waybill
    kind: plain
    purpose: Orders.
    direct_pushes: true
    private: false
"""
    (waybill,) = read_plan(plan_file(tmp_path, text), "o")
    assert not waybill.stamped
    assert not waybill.private


def one_repo(entry: str, org: str = "o") -> str:
    return f"org: {org}\napprovers: [human]\nrepos:\n{entry}"


@pytest.mark.parametrize(
    ("text", "named"),
    [
        (one_repo("  - {name: a, kind: code, purpose: p}\n", org="other"), "other"),
        (one_repo("  - {name: a, kind: library, purpose: p}\n"), "library"),
        (one_repo("  - {name: a, kind: store, purpose: p}\n"), "store"),
        (
            one_repo("  - {name: a, kind: store, store: ledger, purpose: p}\n"),
            "ledger",
        ),
        (
            one_repo(
                "  - {name: twin, kind: code, purpose: p}\n"
                "  - {name: twin, kind: docs, purpose: q}\n"
            ),
            "twin",
        ),
    ],
    ids=["other-org", "unknown-kind", "store-without-store", "unknown-store", "dup"],
)
def test_an_invalid_plan_file_is_refused_naming_the_value(
    tmp_path: Path, text: str, named: str
) -> None:
    with pytest.raises(ValueError, match=named):
        read_plan(plan_file(tmp_path, text), "o")


def test_the_rendered_default_plan_reads_back_as_the_same_plan(
    tmp_path: Path,
) -> None:
    plan = default_plan(
        "o", project="app", description="The app.", approvers=["human", "second"]
    )
    text = render_plan("o", ["human", "second"], plan)
    assert read_plan(plan_file(tmp_path, text), "o") == plan


def test_a_plan_file_without_approvers_is_refused(tmp_path: Path) -> None:
    text = "org: o\napprovers: []\nrepos:\n  - {name: app, kind: code, purpose: p}\n"
    with pytest.raises(ValueError, match="approvers"):
        read_plan(plan_file(tmp_path, text), "o")


def test_a_store_field_on_an_entry_that_is_no_store_is_refused(tmp_path: Path) -> None:
    text = one_repo("  - {name: app, kind: code, store: ledger, purpose: p}\n")
    with pytest.raises(ValueError, match="ledger"):
        read_plan(plan_file(tmp_path, text), "o")


def test_names_differing_only_in_case_are_refused_as_twins(tmp_path: Path) -> None:
    text = one_repo(
        "  - {name: App, kind: code, purpose: p}\n"
        "  - {name: app, kind: docs, purpose: q}\n"
    )
    with pytest.raises(ValueError, match=r"(?i)app"):
        read_plan(plan_file(tmp_path, text), "o")


# The confs meta's sync scripts source are written from these values,
# so a name or login that bash would expand must never leave read_plan.
@pytest.mark.parametrize(
    "name",
    [
        "x$(touch pwned)",
        "a`id`b",
        "a b",
        "a;b",
        "a/b",
        "a\\nb",
        ".",
        "..",
        "",
        "a" * 101,
    ],
)
def test_a_repo_name_the_forge_would_not_accept_is_refused(
    tmp_path: Path, name: str
) -> None:
    text = one_repo(f'  - {{name: "{name}", kind: plain, purpose: p}}\n')
    with pytest.raises(ValueError, match="repo name"):
        read_plan(plan_file(tmp_path, text), "o")


@pytest.mark.parametrize("name", [".github", "a.b_c-D", "9", "a" * 100])
def test_every_name_the_forge_accepts_is_read(tmp_path: Path, name: str) -> None:
    text = one_repo(f'  - {{name: "{name}", kind: plain, purpose: p}}\n')
    assert [repo.name for repo in read_plan(plan_file(tmp_path, text), "o")] == [name]


@pytest.mark.parametrize(
    "login", ["h$(id)", "a b", "-lead", "trail-", "a--b", "a_b", "a" * 40, ""]
)
def test_an_approver_that_is_no_login_is_refused(tmp_path: Path, login: str) -> None:
    text = (
        f'org: o\napprovers: [human, "{login}"]\n'
        "repos:\n  - {name: a, kind: plain, purpose: p}\n"
    )
    with pytest.raises(ValueError, match="approver"):
        read_plan(plan_file(tmp_path, text), "o")


@pytest.mark.parametrize(
    ("text", "named"),
    [
        (TWO_PROJECTS.replace("    kind: code\n    purpose: The app.", ""), "kind"),
        (TWO_PROJECTS.replace("    purpose: The app.\n", ""), "purpose"),
        (TWO_PROJECTS.replace("  - name: app\n", "  -\n"), "name"),
        (TWO_PROJECTS.replace("org: o\n", ""), "org"),
        (TWO_PROJECTS.replace("approvers: [human]\n", ""), "approvers"),
        ("org: o\napprovers: [human]\n", "repos"),
        ("org: o\napprovers: [human]\nrepos:\n  - app\n", "mapping"),
        ("- org\n", "mapping"),
    ],
)
def test_a_missing_required_field_is_refused_by_name(
    tmp_path: Path, text: str, named: str
) -> None:
    with pytest.raises(ValueError, match=named):
        read_plan(plan_file(tmp_path, text), "o")


@pytest.mark.parametrize(
    ("text", "named"),
    [
        (TWO_PROJECTS + "org: other\n", "org.*more than once"),
        (TWO_PROJECTS + "privat: false\n", "privat"),
        (TWO_PROJECTS + "    privat: false\n", "privat"),
        (TWO_PROJECTS + '    private: "no"\n', "private"),
    ],
)
def test_a_loosely_written_org_file_is_refused_naming_the_key(
    tmp_path: Path, text: str, named: str
) -> None:
    with pytest.raises(ValueError, match=named):
        read_plan(plan_file(tmp_path, text), "o")


PINNED = """\
org: o
approvers: [human]
repos:
  - name: app
    kind: code
    purpose: The app.
    template_ref: v5.0.2
  - name: helper
    kind: code
    purpose: The helper.
"""


@pytest.mark.xfail(strict=True)
def test_an_entry_names_the_template_ref_it_is_stamped_at(tmp_path: Path) -> None:
    """Point 5 of #97: the entry, not a flag, names the ref."""
    repos = by_name(read_plan(plan_file(tmp_path, PINNED), "o"))
    assert repos["app"].template_ref == "v5.0.2"
    assert repos["helper"].template_ref is None


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("ref", ["", "-x", "v1 2", "a..b", "v1~1", 5])
def test_a_template_ref_git_would_not_read_as_a_ref_is_refused(
    tmp_path: Path, ref: object
) -> None:
    text = PINNED.replace("template_ref: v5.0.2", f"template_ref: {ref!r}")
    with pytest.raises(ValueError, match="has template_ref="):
        read_plan(plan_file(tmp_path, text), "o")


@pytest.mark.xfail(strict=True)
def test_a_template_ref_on_a_plain_entry_is_refused(tmp_path: Path) -> None:
    text = PINNED.replace(
        "kind: code\n    purpose: The app.", "kind: plain\n    purpose: The app."
    )
    with pytest.raises(ValueError, match="only a stamped entry"):
        read_plan(plan_file(tmp_path, text), "o")
