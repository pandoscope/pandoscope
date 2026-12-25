"""``init repo``: the wizard for a new member repository (#77)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from pandoscope.cli import build_parser
from pandoscope.org.apply import Confirm
from pandoscope.org.forge import run as local_git
from pandoscope.org.planfile import read_plan
from pandoscope.org.verbs import run_init_repo

from .fakes import TAG_COMMIT
from .forgefake import FakeForge, LiveRepo
from .metafixture import AGENT_ID, commit_all, make_meta

TEMPLATE = "pandoscope/agentic-engineering-template/copier.yml"
COPIER_YML = """\
_subdirectory: template
agentic_project_name:
  type: str
  help: The project's name
agentic_license:
  type: str
  default: MIT
agentic_tool: !include other.yml
"""
V510 = "ab" * 20


class Asked:
    """Answer each prompt from a table keyed by the prompt's start; record them."""

    def __init__(self, answers: dict[str, str] | None = None) -> None:
        self.answers = answers or {}
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        for start, answer in self.answers.items():
            if prompt.startswith(start):
                return answer
        msg = f"the wizard asked {prompt!r}, which this test does not answer"
        raise AssertionError(msg)


def forge() -> FakeForge:
    fake = FakeForge()
    fake.files[TEMPLATE] = COPIER_YML
    return fake


def init(
    meta: Path,
    fake: FakeForge,
    ask: Asked,
    *flags: str,
    confirm: Confirm | None = lambda: True,
) -> int:
    args = build_parser().parse_args(["init", "repo", "--meta", str(meta), *flags])
    return run_init_repo(args, run=fake, git=local_git, ask=ask, confirm=confirm)


ALL_FLAGS = ("--name", "new", "--kind", "docs", "--purpose", "New docs.", "--private")


def test_the_entry_is_written_into_the_org_file_and_nothing_on_the_forge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, fake = make_meta(tmp_path), forge()

    code = init(meta, fake, Asked(), *ALL_FLAGS)

    assert code == 0
    plan = {repo.name: repo for repo in read_plan(meta / "org.yml", "o")}
    assert list(plan) == ["meta", "waybill", "lean", "new"]
    assert plan["new"].purpose == "New docs."
    assert plan["new"].private
    assert plan["new"].answers["agentic_project_kind"] == "docs"
    assert fake.writes() == []
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == f"pandoscope apply repo new --meta {meta}"


def test_the_wizard_asks_only_what_the_flags_and_the_org_file_leave_open(
    tmp_path: Path,
) -> None:
    meta = make_meta(tmp_path)
    ask = Asked({"kind": "code", "purpose": "Trial two.", "private": "y"})

    init(meta, forge(), ask, "--name", "lean2")

    assert [prompt.split()[0] for prompt in ask.prompts] == [
        "kind",
        "purpose",
        "private?",
    ]
    plan = {repo.name: repo for repo in read_plan(meta / "org.yml", "o")}
    assert plan["lean2"].purpose == "Trial two."


def test_a_name_the_org_file_lists_is_refused_and_the_file_kept(
    tmp_path: Path,
) -> None:
    meta = make_meta(tmp_path)
    before = (meta / "org.yml").read_text()
    with pytest.raises(ValueError, match="lean"):
        init(meta, forge(), Asked(), "--name", "lean", "--kind", "code")
    assert (meta / "org.yml").read_text() == before


def test_a_first_org_file_lists_every_repository_of_the_live_listing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta, fake = make_meta(tmp_path, org_yml=None), forge()
    fake.repos["meta"] = LiveRepo("meta", True, "Org config.", ["main"])
    fake.repos["waybill"] = LiveRepo("waybill", True, "", ["main"])
    fake.files["o/meta/.copier-answers.agentic.yml"] = (
        "agentic_subtemplate: template\nagentic_project_kind: docs\n"
    )
    ask = Asked(
        {
            "purpose of o/waybill": "Orders.",
            "agent": "helper-bot",
            "approvers": "human, other",
        }
    )

    init(meta, fake, ask, *ALL_FLAGS)

    data = yaml.safe_load((meta / "org.yml").read_text())
    assert data["org"] == "o"
    assert data["agent"] == "helper-bot"
    assert data["approvers"] == ["human", "other"]
    entries = {entry["name"]: entry for entry in data["repos"]}
    assert list(entries) == ["meta", "waybill", "new"]
    assert entries["meta"]["kind"] == "docs"
    assert entries["meta"]["purpose"] == "Org config."
    assert entries["waybill"] == {
        "name": "waybill",
        "kind": "plain",
        "purpose": "Orders.",
        "direct_pushes": True,
    }
    out = capsys.readouterr().out
    asked = out.split("purpose of o/waybill")[0]
    assert "o/waybill: purpose" in asked
    # Finding 10 (c) of the trial of #86: where the answers go.
    assert (
        "the answers go into org.yml only; setting the repositories' descriptions"
        " on the forge is a separate step"
    ) in asked
    assert fake.writes() == []


def test_the_last_screen_shows_what_the_repository_would_get(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta = make_meta(tmp_path)

    init(meta, forge(), Asked(), *ALL_FLAGS)

    out = capsys.readouterr().out
    assert "o/new: member of o; config " in out
    assert 'setting has_wiki = false (repo-settings.conf: "has_wiki|false|all")' in out
    assert "variable LABELS_SYNC_ENABLED = true (actions-credentials.conf:" in out
    secret = meta / ".secrets" / "LABELS_TOKEN"
    assert f"secret LABELS_TOKEN from {secret}: present" in out
    assert "protection rule protect-main (repo-rulesets.conf:" in out
    assert "collaborator rule: every direct non-owner collaborator held at" in out
    assert "app o-release-bot" in out
    assert "sibling meta of kind docs gets variable DOCS_SITE" in out
    assert f"template at v5.1.0, commit {V510}" in out
    assert "answer agentic_project_kind = docs (the entry)" in out
    assert "answer agentic_license = MIT (the template's default)" in out
    assert "agent helper-bot: member of o; the org's base permission write" in out
    assert "NOTE" in out
    assert (
        "owner's step: commit org.yml on a branch, open a pull request to o's"
        " config repository, and wait for its checks" in out
    )
    assert (
        "owner's step: then run, from that branch at the owner's terminal,"
        " and approve its plan; after it, have an approver (human) approve"
        " the pull request with the snapshot, and merge it" in out
    )


@pytest.mark.parametrize(
    ("allowed", "named"),
    [
        (
            {"CLOSES": "closing", "FIXES": "closing", "ADVANCES": "non-closing"},
            "CLOSES, FIXES or ADVANCES",
        ),
        ({"SHIPS": "closing"}, "SHIPS"),
    ],
)
def test_the_owners_step_names_the_config_repository_s_keywords_and_branch_pattern(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    allowed: dict[str, str],
    named: str,
) -> None:
    """#160: the config pull request's ticket gate, said before it opens."""
    meta = make_meta(tmp_path)
    keywords = meta / ".github" / "reference-keywords.json"
    keywords.parent.mkdir()
    pattern = r"work/(\d+)-"
    keywords.write_text(json.dumps({"allowed": allowed, "branch_pattern": pattern}))
    commit_all(meta, "chore: the ticket gate's keywords")

    init(meta, forge(), Asked(), *ALL_FLAGS)

    assert (
        "owner's step: commit org.yml on a branch that matches the branch_pattern"
        f" {pattern}, open a pull request to o's config repository whose body"
        f" references its ticket with {named} #<ticket>"
        " (.github/reference-keywords.json), and wait for its checks"
    ) in capsys.readouterr().out.splitlines()


@pytest.mark.xfail(strict=True, reason="red: #160")
def test_without_the_keywords_file_the_owners_step_names_none_and_says_why(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """#160: a config repository without a ticket gate still gets its step."""
    meta = make_meta(tmp_path)

    assert init(meta, forge(), Asked(), *ALL_FLAGS) == 0

    lines = capsys.readouterr().out.splitlines()
    assert (
        "owner's step: commit org.yml on a branch, open a pull request to o's"
        " config repository, and wait for its checks"
    ) in lines
    assert (
        f"NOTE {meta} holds no .github/reference-keywords.json: the owner's step"
        " names no reference keyword and no branch pattern"
    ) in lines


def test_the_collaborator_rule_says_why_it_leaves_the_agent_s_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 5 of the #86 review: 'held at triage' beside 'grants it write'."""
    meta = make_meta(tmp_path)

    init(meta, forge(), Asked(), *ALL_FLAGS)

    line = next(
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("collaborator rule:")
    )
    assert "every direct non-owner collaborator held at triage" in line
    assert "access through membership of o, as the agent's, is left as it is" in line


COMMENTED_ORG_YML = """\
# The org's repositories; status and apply read this file.
org: o
agent: helper-bot  # the login the org's sessions act as
approvers: [human]
repos:
  # The config repository itself.
  - name: meta
    kind: docs
    purpose: Org config.

  - name: waybill  # takes direct pushes
    kind: plain
    purpose: Orders.
    direct_pushes: true
  - name: lean
    purpose: A trial project.
    kind: code
"""


def test_init_keeps_every_comment_and_the_order_of_the_org_file(
    tmp_path: Path,
) -> None:
    """Ruling 3 of #75 (2026-11-30): the rest of the file stays byte for byte."""
    meta = make_meta(tmp_path, org_yml=COMMENTED_ORG_YML)

    init(meta, forge(), Asked(), *ALL_FLAGS)

    assert (meta / "org.yml").read_text() == COMMENTED_ORG_YML + (
        "  - name: new\n    kind: docs\n    purpose: New docs.\n"
        "    template_ref: v5.1.0\n"
    )


def test_the_screen_is_shown_and_confirmed_before_the_entry_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Second-round ruling 4 of #75: one confirmation of content, then the write."""
    meta = make_meta(tmp_path)
    before = (meta / "org.yml").read_text()
    seen: list[str] = []

    def confirm() -> bool:
        seen.append(capsys.readouterr().out)
        assert (meta / "org.yml").read_text() == before
        return True

    assert init(meta, forge(), Asked(), *ALL_FLAGS, confirm=confirm) == 0

    assert f"pandoscope apply repo new --meta {meta}" in seen[0]
    assert "new" in [repo.name for repo in read_plan(meta / "org.yml", "o")]
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == f"pandoscope apply repo new --meta {meta}"


def test_a_declined_screen_writes_nothing(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    before = (meta / "org.yml").read_text()

    code = init(meta, forge(), Asked(), *ALL_FLAGS, confirm=lambda: False)

    assert code == 1
    assert (meta / "org.yml").read_text() == before


def test_without_a_terminal_init_shows_the_screen_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta = make_meta(tmp_path)
    before = (meta / "org.yml").read_text()

    code = init(meta, forge(), Asked(), *ALL_FLAGS, confirm=None)

    assert code == 1
    assert (meta / "org.yml").read_text() == before
    out = capsys.readouterr().out
    assert "o/new: member of o; config " in out
    assert out.splitlines()[-1].startswith("not written: init writes the entry")


def test_a_screen_that_fails_leaves_the_org_file_unchanged(tmp_path: Path) -> None:
    """The review's first walk: the template's copier.yml could not be read."""
    meta = make_meta(tmp_path)
    before = (meta / "org.yml").read_text()

    with pytest.raises(RuntimeError, match=r"copier\.yml"):
        init(meta, FakeForge(), Asked(), *ALL_FLAGS)

    assert (meta / "org.yml").read_text() == before


def test_the_screen_shows_the_entry_itself_first_with_where_each_field_came_from(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Second-round finding 6 of #75: "private" is the first thing to check."""
    meta = make_meta(tmp_path)
    ask = Asked({"purpose": "Trial two.", "private": "y"})

    init(meta, forge(), ask, "--name", "lean2", "--kind", "code")

    lines = capsys.readouterr().out.splitlines()
    first = next(
        i for i, line in enumerate(lines) if line.startswith("o/lean2: member")
    )
    assert lines[first + 1 : first + 6] == [
        "entry name: lean2 (a flag)",
        "entry kind: code (a flag)",
        "entry purpose: Trial two. (asked)",
        "entry visibility: private (asked)",
        "entry direct_pushes: false (the default; init does not ask it)",
    ]


TEMPLATED_COPIER_YML = """\
agentic_repo_host:
  type: str
  default: |-
    {%- if agentic_forge == 'github' -%}
    github.com
    {%- else -%}
    {{ agentic_forgejo_host }}
    {%- endif %}
  when: false
agentic_mirror_slug:
  type: str
  default: "{{ agentic_project_slug | upper }}-mirror"
agentic_repo_admin:
  type: str
  default: |-
    {%- set found = resolve_repo_admin() -%}
    {{ found }}
agentic_admin_contact:
  type: str
  default: "{{ agentic_repo_admin }}@example.com"
"""


def test_a_templated_default_is_rendered_or_said_to_be_computed_at_stamp_time(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Finding 0 of the trial of #86: the screen printed a default's Jinja source."""
    meta, fake = make_meta(tmp_path), forge()
    fake.files[TEMPLATE] = TEMPLATED_COPIER_YML

    init(meta, fake, Asked(), *ALL_FLAGS)

    out = capsys.readouterr().out
    assert "{{" not in out
    assert "{%" not in out
    assert "answer agentic_repo_host = github.com (the template's default)" in out
    assert "answer agentic_mirror_slug = NEW-mirror (the template's default)" in out
    for key in ("agentic_repo_admin", "agentic_admin_contact"):
        assert f"answer {key}: the template's default, computed at stamp time" in out


def test_without_a_terminal_init_asks_nothing_and_names_the_flags_it_lacks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Point 1 of #97: no question, and so no traceback from input()."""
    meta = make_meta(tmp_path)
    before = (meta / "org.yml").read_text()
    ask = Asked()

    code = init(meta, forge(), ask, "--name", "new", confirm=None)

    assert code == 2
    assert ask.prompts == []
    assert (meta / "org.yml").read_text() == before
    last = capsys.readouterr().out.splitlines()[-1]
    assert last.startswith("not written:")
    for flag in ("--kind", "--purpose", "--private or --public"):
        assert flag in last
    assert "--name" not in last


def test_without_a_terminal_a_field_no_flag_gives_is_refused(tmp_path: Path) -> None:
    """A first org file's field the forge does not hold has no flag."""
    meta, fake = make_meta(tmp_path, org_yml=None), forge()
    fake.repos["waybill"] = LiveRepo("waybill", True, "", ["main"])
    flags = (*ALL_FLAGS, "--agent", "helper-bot", "--approver", "human")

    with pytest.raises(ValueError, match=r"purpose of o/waybill.*terminal"):
        init(meta, fake, Asked(), *flags, confirm=None)

    assert not (meta / "org.yml").exists()


@pytest.mark.parametrize(
    ("flag", "field"),
    [(("--agent", "other-bot"), "agent"), (("--approver", "someone"), "approvers")],
)
def test_a_flag_for_what_the_org_file_names_is_refused_and_the_file_s_value_stands(
    tmp_path: Path, flag: tuple[str, str], field: str
) -> None:
    """Point 2 of #97: the flag was ignored silently."""
    meta = make_meta(tmp_path)
    before = (meta / "org.yml").read_text()
    ask = Asked()

    with pytest.raises(ValueError, match=rf"{flag[0]} {flag[1]} refused") as refused:
        init(meta, forge(), ask, *ALL_FLAGS, *flag)

    assert f"names {field}" in str(refused.value)
    assert "stands" in str(refused.value)
    assert ask.prompts == []
    assert (meta / "org.yml").read_text() == before


def test_a_flag_that_equals_what_the_org_file_names_changes_nothing(
    tmp_path: Path,
) -> None:
    meta = make_meta(tmp_path)
    flags = ("--agent", "helper-bot", "--approver", "human")

    assert init(meta, forge(), Asked(), *ALL_FLAGS, *flags) == 0

    data = yaml.safe_load((meta / "org.yml").read_text())
    assert (data["agent"], data["approvers"]) == ("helper-bot", ["human"])


def test_the_entry_records_the_template_ref_the_screen_shows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Point 5 of #97: the screen and the stamp name the same commit."""
    meta = make_meta(tmp_path)

    init(meta, forge(), Asked(), *ALL_FLAGS, "--template-ref", "v5.0.2")

    plan = {repo.name: repo for repo in read_plan(meta / "org.yml", "o")}
    assert plan["new"].template_ref == "v5.0.2"
    out = capsys.readouterr().out
    assert "entry template_ref: v5.0.2 (a flag)" in out
    assert f"template at v5.0.2, commit {TAG_COMMIT}" in out


def test_without_the_flag_the_entry_records_the_default_template_ref(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta = make_meta(tmp_path)

    init(meta, forge(), Asked(), *ALL_FLAGS)

    plan = {repo.name: repo for repo in read_plan(meta / "org.yml", "o")}
    assert plan["new"].template_ref == "v5.1.0"
    assert "entry template_ref: v5.1.0 (the default)" in capsys.readouterr().out


def test_a_template_ref_for_a_plain_entry_is_refused(tmp_path: Path) -> None:
    meta = make_meta(tmp_path)
    before = (meta / "org.yml").read_text()
    flags = ("--name", "new", "--kind", "plain", "--purpose", "P.", "--private")

    with pytest.raises(ValueError, match=r"--template-ref v5\.0\.2 refused"):
        init(meta, forge(), Asked(), *flags, "--template-ref", "v5.0.2")

    assert (meta / "org.yml").read_text() == before


def test_a_first_org_file_lists_every_field_it_lacks_on_one_screen_then_asks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Point 6 of #97, as #77 says: the fields a first org file lacks, in one screen."""
    meta, fake = make_meta(tmp_path, org_yml=None), forge()
    fake.repos["waybill"] = LiveRepo("waybill", True, "", ["main"])
    screens: list[str] = []
    answers = {
        "purpose of o/waybill": "Orders.",
        "agent": "helper-bot",
        "approvers": "human",
        "kind": "code",
        "purpose of new": "New.",
        "private": "y",
    }

    class Watched(Asked):
        def __call__(self, prompt: str) -> str:
            if not self.prompts:
                screens.append(capsys.readouterr().out)
            return super().__call__(prompt)

    ask = Watched(answers)
    init(meta, fake, ask, "--name", "new")

    assert [prompt.split(":")[0] for prompt in ask.prompts][:3] == [
        "purpose of o/waybill",
        "agent login the org's sessions act as",
        "approvers (comma-separated logins)",
    ]
    assert [prompt.split()[0] for prompt in ask.prompts][3:] == [
        "kind",
        "purpose",
        "private?",
    ]
    screen = screens[0]
    for field in ("o/waybill: purpose", "org.yml: agent", "org.yml: approvers"):
        assert f"  {field}\n" in screen


def test_the_last_screen_prints_the_entry_s_commit_as_the_org_s_agent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Point 8 of #97: every commit the tool prints is the agent's, signed."""
    meta = make_meta(tmp_path)

    assert init(meta, forge(), Asked(), *ALL_FLAGS) == 0

    lines = capsys.readouterr().out.splitlines()
    config = (meta / ".secrets" / "agent.gitconfig").absolute()
    email = f"{AGENT_ID}+helper-bot@users.noreply.github.com"
    commit = next(line for line in lines if line.startswith("org.yml: "))
    assert (
        f"git -C {meta} add org.yml && git -C {meta} -c include.path={config}"
        f" -c user.name=helper-bot -c user.email={email} commit -S -m"
    ) in commit
    assert lines[-1] == f"pandoscope apply repo new --meta {meta}"


def test_without_the_agent_s_signing_setup_the_commit_line_is_manual(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    meta = make_meta(tmp_path)
    (meta / ".secrets" / "agent.gitconfig").unlink()

    assert init(meta, forge(), Asked(), *ALL_FLAGS) == 0

    lines = capsys.readouterr().out.splitlines()
    commit = next(line for line in lines if "org.yml: " in line and "git -C" in line)
    assert commit.startswith("MANUAL   org.yml: ")
    assert "once the org's agent can sign its commit" in commit
    assert "agent.gitconfig is missing" in commit
