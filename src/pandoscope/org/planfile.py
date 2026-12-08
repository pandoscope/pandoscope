"""
An org's repo plan as a file in its meta repo.

The file names the org, its approvers and one entry per repo;
``read_plan`` turns it into the ``Repo`` list every org phase reads,
``render_plan`` writes a plan back in the same format.
Format authority: ``read_plan``'s docstring.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from pandoscope.org.orgsection import SECTION_KEY, OrgSection, parse_section
from pandoscope.org.plan import STORES, Repo, _project_answers, _store_answers

KINDS = ("code", "docs", "store", "plain")
# What the forge accepts; `.` and `..` match but are no repo names.
REPO_NAME = re.compile(r"[A-Za-z0-9._-]{1,100}")
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")
# A tag, branch or commit as git names it: no option, no space, no revision syntax.
TEMPLATE_REF = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_/-]|\.(?!\.)){0,199}")
# The keys each kind of file and each entry may hold; any other is a typo.
ORG_FILE_KEYS = ("org", "agent", "approvers", SECTION_KEY, "repos")
REPO_FILE_KEYS = ("owner", "agent", "approvers", "repo")
ENTRY_KEYS = (
    "name",
    "purpose",
    "kind",
    "store",
    "title",
    "description",
    "private",
    "direct_pushes",
    "template_ref",
)
FLAGS = ("private", "direct_pushes")


class _StrictLoader(yaml.SafeLoader):
    """A safe loader that refuses a mapping naming one key more than once."""


def _unique_mapping(
    loader: _StrictLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[Any, Any]:
    loader.flatten_mapping(node)
    seen: set[Any] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            msg = f"line {key_node.start_mark.line + 1} names {key!r} more than once"
            raise ValueError(msg)
        seen.add(key)
    return loader.construct_mapping(node, deep)


_StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping
)


def _load(path: Path) -> object:
    """
    Return the YAML document at ``path``.

    Raises ValueError naming ``path`` for a key named twice in one mapping,
    where plain YAML would let the last one win, and for YAML that does not parse.
    """
    try:
        # _StrictLoader is a SafeLoader that only adds the duplicate-key refusal.
        return yaml.load(path.read_text(), Loader=_StrictLoader)  # noqa: S506
    except (ValueError, yaml.YAMLError) as error:
        msg = f"{path}: {error}"
        raise ValueError(msg) from error


def _known(path: Path, where: str, data: dict[str, Any], keys: tuple[str, ...]) -> None:
    """Refuse ``data`` when it holds a key outside ``keys``, naming every such key."""
    unknown = [str(key) for key in data if key not in keys]
    if unknown:
        msg = f"{path}: {where} has unknown keys {unknown}; expected some of {keys}"
        raise ValueError(msg)


def read_plan(path: Path, org: str) -> list[Repo]:
    """
    Return the repo plan the YAML file at ``path`` declares for ``org``.

    ``read_plan`` reads these keys from the file:

    - ``org``: the org the plan is for.
    - ``approvers``: the human logins whose Approve satisfies the merge gate.
      Each must be a forge login.
    - ``repos``: one entry per repo.
    - ``org_settings``, optional: the org section, as ``orgsection.parse_section``
      reads it.

    and these fields from each entry:

    - ``name``: the repo's name: 1 to 100 letters, digits, ``.``, ``_`` and ``-``,
      and neither ``.`` nor ``..``.
    - ``purpose``: its description on the forge.
    - ``kind``: ``code``, ``docs``, ``store`` or ``plain``.
    - ``store``: the store subtemplate it is stamped from,
      for ``kind: store`` only.
    - ``title``, optional: the stamped project name, by default the name.
    - ``description``, optional: the stamped project description,
      by default the purpose.
    - ``private``, optional: true by default.
    - ``direct_pushes``, optional: false by default.
    - ``template_ref``, optional, for a stamped entry only: the template ref
      it is stamped at, a tag, branch or commit; by default
      ``pandoscope.stamp.TEMPLATE_REF``.

    Raises ValueError naming the offending value
    when the file does not hold a valid plan for ``org``:
    a required key missing, a key named twice in one mapping, a key not listed here,
    a ``private`` or ``direct_pushes`` that is not a boolean,
    or a ``template_ref`` that is not a ref or is on a plain entry.
    """
    # DECISION:IFACE — YAML, not TOML as #46 sketched:
    # PyYAML is already a dependency and also writes the file (render_plan);
    # TOML would need a writer.
    data = _load(path)
    if not isinstance(data, dict):
        msg = f"plan file {path} holds no mapping"
        raise ValueError(msg)
    _require(path, "the plan file", data, ("org", "approvers", "repos"))
    _known(path, "the plan file", data, ORG_FILE_KEYS)
    if data["org"] != org:
        msg = f"plan file {path} is for org={data['org']!r}, not org={org!r}"
        raise ValueError(msg)
    gate = _gate(path, data["approvers"])
    if SECTION_KEY in data:
        parse_section(path, data[SECTION_KEY])
    entries = data["repos"]
    if not isinstance(entries, list):
        msg = f"plan file {path} has repos={entries!r}; expected a list of entries"
        raise ValueError(msg)
    for index, entry in enumerate(entries, 1):
        _check_entry(path, entry, f"repos entry {index}")
    names = [entry["name"] for entry in entries]
    # The forge treats repo names case-insensitively, so App and app are twins.
    folded = [name.lower() for name in names]
    twins = sorted({name for name in names if folded.count(name.lower()) > 1})
    if twins:
        msg = f"plan file {path} names repos more than once: {twins}"
        raise ValueError(msg)
    return [_repo(org, entry, gate) for entry in entries]


def read_section(path: Path) -> OrgSection | None:
    """
    Return the org section of the org file at ``path``; None when it has none.

    Raises ValueError as ``orgsection.parse_section`` does,
    and for a file that does not parse.
    """
    data = _load(path)
    if not isinstance(data, dict) or SECTION_KEY not in data:
        return None
    return parse_section(path, data[SECTION_KEY])


def read_own_entries(path: Path, org: str) -> dict[str, Repo]:
    """
    Return each entry of the org file at ``path`` by name, as it reads by itself.

    Each is read as ``read_plan`` reads it, but without the merge-gate answers
    that the file's approvers give every gated entry: a change of the approvers
    changes no entry's own fields.
    Raises what ``read_plan`` raises.
    """
    read_plan(path, org)
    data = _load(path)
    assert isinstance(data, dict)  # noqa: S101 - checked by read_plan
    return {entry["name"]: _repo(org, entry, {}) for entry in data["repos"]}


def read_entry(path: Path) -> tuple[str, Repo]:
    """
    Return the owner and the repo that the repo-mode file at ``path`` declares.

    A repo-mode file is how one repository is managed without an org file:
    ``owner`` (an org or a user account), ``approvers``,
    and one entry under ``repo`` in the same fields an org file's entries have.
    It is read as strictly as ``read_plan`` reads an org file.
    Raises ValueError naming the offending value.
    """
    data = _load(path)
    if not isinstance(data, dict):
        msg = f"repo-mode file {path} holds no mapping"
        raise ValueError(msg)
    if "repos" in data or "org" in data:
        msg = f"{path} is an org file, not a repo-mode file; give it to org commands"
        raise ValueError(msg)
    _known(path, "the repo-mode file", data, REPO_FILE_KEYS)
    owner = data.get("owner")
    if not isinstance(owner, str) or not LOGIN.fullmatch(owner):
        msg = f"repo-mode file {path} has owner={owner!r}; expected a forge login"
        raise ValueError(msg)
    entry = data.get("repo")
    if isinstance(entry, list):
        msg = f"{path} has a list under repo; a repo-mode file holds one entry"
        raise ValueError(msg)
    if not isinstance(entry, dict):
        msg = f"repo-mode file {path} has no repo entry"
        raise ValueError(msg)
    gate = _gate(path, data.get("approvers"))
    _check_entry(path, entry, "the repo entry")
    return owner, _repo(owner, entry, gate)


def read_agent(path: Path) -> str | None:
    """
    Return the agent login an org file or a repo-mode file names under ``agent``.

    It is the account the org's agent sessions act as;
    the check verifies that it can push.
    Returns None when the file names none.
    Raises ValueError when ``agent`` is not a forge login.
    """
    data = _load(path)
    agent = data.get("agent") if isinstance(data, dict) else None
    if agent is None:
        return None
    if not isinstance(agent, str) or not LOGIN.fullmatch(agent):
        msg = f"{path} has agent={agent!r}; expected a forge login"
        raise ValueError(msg)
    return agent


def read_approvers(path: Path) -> list[str]:
    """
    Return the human logins an org file names under ``approvers``.

    Raises ValueError, as the merge gate does, for none or one that is not a login.
    """
    data = _load(path)
    approvers = data.get("approvers") if isinstance(data, dict) else None
    _gate(path, approvers)
    assert isinstance(approvers, list)  # noqa: S101 - checked by _gate
    return [str(approver) for approver in approvers]


def _gate(path: Path, approvers: object) -> dict[str, str]:
    """The merge-gate answers for ``approvers``, each checked to be a forge login."""
    if not approvers or not isinstance(approvers, list):
        msg = f"{path} has no approvers; the merge gate needs at least one"
        raise ValueError(msg)
    # DECISION:SEC — names and logins are checked where the file is read:
    # meta's sync scripts source the confs written from them,
    # so a value bash would expand must never become a Repo.
    for approver in approvers:
        if not isinstance(approver, str) or not LOGIN.fullmatch(approver):
            msg = f"{path} has approver={approver!r}; expected a forge login"
            raise ValueError(msg)
    return {
        "agentic_merge_approval_gate": "true",
        "agentic_merge_approvers": ",".join(approvers),
    }


def _require(
    path: Path, where: str, data: dict[str, Any], fields: tuple[str, ...]
) -> None:
    """Refuse ``data`` when it lacks any of ``fields``, naming every one it lacks."""
    missing = [name for name in fields if name not in data]
    if missing:
        msg = f"{path}: {where} lacks {', '.join(missing)}"
        raise ValueError(msg)


def _check_entry(path: Path, entry: object, where: str) -> None:
    """Refuse an entry that is no mapping, lacks a required field or has a bad name."""
    if not isinstance(entry, dict):
        msg = f"{path}: {where} is {entry!r}, not a mapping of its fields"
        raise ValueError(msg)
    _require(path, where, entry, ("name",))
    _check_name(path, entry["name"])
    where = f"repo={entry['name']!r}"
    _require(path, where, entry, ("kind", "purpose"))
    _known(path, where, entry, ENTRY_KEYS)
    for flag in FLAGS:
        if flag in entry and not isinstance(entry[flag], bool):
            msg = f"{path}: {where} has {flag}={entry[flag]!r}; expected true or false"
            raise ValueError(msg)
    ref = entry.get("template_ref")
    if "template_ref" in entry and not (
        isinstance(ref, str) and TEMPLATE_REF.fullmatch(ref)
    ):
        msg = (
            f"{path}: {where} has template_ref={ref!r};"
            " expected a tag, branch or commit of the template"
        )
        raise ValueError(msg)


def _check_name(path: Path, name: object) -> None:
    named = isinstance(name, str) and REPO_NAME.fullmatch(name)
    if not named or name in (".", ".."):
        msg = (
            f"{path} has repo name={name!r};"
            " expected 1 to 100 of letters, digits, '.', '_' and '-'"
        )
        raise ValueError(msg)


def _repo(org: str, entry: dict[str, Any], gate: dict[str, str]) -> Repo:
    name = entry["name"]
    kind = entry["kind"]
    if kind not in KINDS:
        msg = f"repo={name!r} has kind={kind!r}; expected one of {KINDS}"
        raise ValueError(msg)
    if kind != "store" and "store" in entry:
        msg = (
            f"repo={name!r} of kind={kind!r} has store={entry['store']!r};"
            " only a store has one"
        )
        raise ValueError(msg)
    if kind == "plain" and "template_ref" in entry:
        msg = (
            f"repo={name!r} of kind 'plain' has template_ref={entry['template_ref']!r};"
            " only a stamped entry has one"
        )
        raise ValueError(msg)
    if kind == "store" and entry.get("store") not in STORES:
        msg = (
            f"repo={name!r} of kind 'store' has store={entry.get('store')!r};"
            f" expected one of {STORES}"
        )
        raise ValueError(msg)
    # DECISION:SCOPE — store names are data:
    # a repo's store comes from its `store` field, never from its name
    # (#46, prefixed store names).
    direct_pushes = bool(entry.get("direct_pushes", False))
    # A repo that takes direct pushes stays out of the merge gate,
    # so it gets no approval answers (as session-memory in default_plan).
    own_gate = {} if direct_pushes else gate
    if kind == "plain":
        answers: dict[str, str] = {}
    elif kind == "store":
        answers = _store_answers(entry["store"], own_gate)
    else:
        answers = _project_answers(
            org,
            entry.get("title", name),
            name,
            kind,
            own_gate,
            entry.get("description", entry["purpose"]),
        )
    return Repo(
        name,
        entry["purpose"],
        answers,
        private=bool(entry.get("private", True)),
        direct_pushes=direct_pushes,
        template_ref=entry.get("template_ref"),
    )


def render_plan(org: str, approvers: list[str], plan: list[Repo]) -> str:
    """
    Return ``plan`` for ``org`` as the YAML ``read_plan`` reads.

    Optional fields are written only where they differ from their default,
    so the file shows what is particular about each repo.
    """
    data = {
        "org": org,
        "approvers": approvers,
        "repos": [entry_data(repo) for repo in plan],
    }
    return yaml.safe_dump(data, sort_keys=False, width=100)


def entry_data(repo: Repo) -> dict[str, Any]:
    """Return ``repo`` as an entry ``read_plan`` reads, optional fields left out."""
    entry: dict[str, Any] = {"name": repo.name}
    subtemplate = repo.answers.get("agentic_subtemplate")
    if not repo.stamped:
        entry["kind"] = "plain"
    elif subtemplate != "template":
        entry["kind"] = "store"
        entry["store"] = subtemplate
    else:
        entry["kind"] = repo.answers["agentic_project_kind"]
        if repo.answers["agentic_project_name"] != repo.name:
            entry["title"] = repo.answers["agentic_project_name"]
        if repo.answers["agentic_project_description"] != repo.purpose:
            entry["description"] = repo.answers["agentic_project_description"]
    entry["purpose"] = repo.purpose
    if not repo.private:
        entry["private"] = False
    if repo.direct_pushes:
        entry["direct_pushes"] = True
    if repo.template_ref:
        entry["template_ref"] = repo.template_ref
    return entry
