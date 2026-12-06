"""
``init repo``: the wizard for a new member repository (#77).

It changes nothing on the forge. It asks only what cannot be derived,
shows what the repository would get, and writes the entry into the org file
``org.yml`` of the config checkout once that screen is confirmed;
it ends with the ``apply`` command.
An org without an org file gets its first one, listing every repository
of the org's live listing, so no command reads a partial file as the whole org.
"""

from __future__ import annotations

import base64
import io
import json
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from ruamel.yaml import YAML

from pandoscope.org.blockyaml import block_yaml
from pandoscope.org.forge import Run
from pandoscope.org.member import ORG_FILE
from pandoscope.org.orgconf import admits, read_org_conf
from pandoscope.org.plan import STORES
from pandoscope.org.planfile import KINDS, read_agent, read_plan
from pandoscope.org.seed import ANSWERS_FILE
from pandoscope.stamp import TEMPLATE_REF

Ask = Callable[[str], str]
# The ruleset whose absence marks a repository that takes direct pushes.
GATE_RULESET = "protect-main"


@dataclass(frozen=True)
class Given:
    """
    What the caller answered with flags; None asks for it.

    ``private`` None asks for the visibility;
    ``approvers`` empty asks for them when the org file names none;
    ``template_ref`` None writes the default ref into a stamped entry.
    """

    name: str | None = None
    kind: str | None = None
    store: str | None = None
    purpose: str | None = None
    private: bool | None = None
    agent: str | None = None
    approvers: list[str] = field(default_factory=list)
    template_ref: str | None = None


def unanswered(meta: Path, given: Given) -> list[str]:
    """
    Return the flags whose absence would make the wizard ask; empty when none.

    The agent and the approvers count only where ``meta``'s org file names none.
    A first org file's fields the forge does not hold have no flag:
    ``no_terminal`` refuses them when they come up.
    """
    org_file = meta / ORG_FILE
    data = yaml.safe_load(org_file.read_text()) if org_file.exists() else None
    named = data if isinstance(data, dict) else {}
    wanted = {
        "--name": given.name,
        "--kind": given.kind,
        "--purpose": given.purpose,
        "--private or --public": given.private,
        "--agent": given.agent or named.get("agent"),
        "--approver": given.approvers or named.get("approvers"),
    }
    if given.kind == "store":
        wanted["--store"] = given.store
    return [flag for flag, value in wanted.items() if value is None or value == []]


def no_terminal(prompt: str) -> str:
    """
    Refuse to ask ``prompt``: there is no terminal to ask at.

    Raises ValueError naming the question, always.
    """
    msg = (
        f"not written: init would ask {prompt.strip().rstrip(':')!r}, no flag"
        " gives it, and there is no terminal to ask at: run init at a terminal"
    )
    raise ValueError(msg)


# A field of an entry the forge does not hold: the entry, and the field's name.
Missing = list[tuple[dict[str, object], str]]


def existing_entries(
    org: str, meta: Path, run: Run
) -> tuple[list[dict[str, object]], Missing]:
    """
    Return an org file entry for every repository of ``org``'s live listing.

    Each entry's fields are derived where the forge holds them:
    the purpose from the description, the visibility,
    the kind from the stamp's ``.copier-answers.agentic.yml`` (``plain`` without one),
    and ``direct_pushes`` from a ``protect-main`` entry of the confs that leaves it out.
    Returns the entries, and each field the forge does not hold,
    which ``first_org_file`` asks.
    Raises what ``run`` raises.
    """
    pages = json.loads(
        run(
            ["gh", "api", "--paginate", "--slurp", f"orgs/{org}/repos?per_page=100"],
            None,
        )
    )
    gates = [
        rule
        for rule in read_org_conf(meta).rules
        if rule.kind == "ruleset" and rule.name == GATE_RULESET
    ]
    entries: list[dict[str, object]] = []
    missing: Missing = []
    for item in (item for page in pages for item in page):
        name = item["name"]
        entry: dict[str, object] = {"name": name}
        entry.update(_kind(org, name, run))
        if "kind" not in entry:
            missing.append((entry, "kind"))
        entry["purpose"] = item.get("description") or None
        if entry["purpose"] is None:
            missing.append((entry, "purpose"))
        if not item["private"]:
            entry["private"] = False
        if gates and not any(admits(rule.scope, name) for rule in gates):
            entry["direct_pushes"] = True
        entries.append(entry)
    return entries, missing


def first_org_file(
    org: str, meta: Path, name: str, given: Given, *, run: Run, ask: Ask
) -> dict[str, Any]:
    """
    Return the content of ``org``'s first org file, before the new entry.

    It lists ``existing_entries``. Every field it lacks is listed on one screen,
    the entries' fields the forge does not hold and the agent and approvers
    ``given`` leaves open, then asked in that order (point 6 of #97, as #77 says).
    Raises ValueError, before any question, when ``name`` is on the forge already;
    and what ``run`` raises.
    """
    entries, missing = existing_entries(org, meta, run)
    if name.lower() in [str(entry["name"]).lower() for entry in entries]:
        msg = f"{org}/{name} exists on the forge already; pick another name"
        raise ValueError(msg)
    data: dict[str, Any] = {
        "org": org,
        "agent": given.agent,
        "approvers": given.approvers or None,
        "repos": entries,
    }
    wanted = [field for field in ("agent", "approvers") if not data[field]]
    if missing or wanted:
        print(f"The first {ORG_FILE} lists every repository of {org};")
        print("the forge does not hold these fields, asked next:")
        for entry, field_name in missing:
            print(f"  {org}/{entry['name']}: {field_name}")
        for field_name in wanted:
            print(f"  {ORG_FILE}: {field_name}")
        if any(field_name == "purpose" for _, field_name in missing):
            # Finding 10 (c) of the trial of #86: the forge keeps its descriptions.
            print(
                f"the answers go into {ORG_FILE} only; setting the repositories'"
                " descriptions on the forge is a separate step"
            )
    for entry, field_name in missing:
        entry[field_name] = ask(f"{field_name} of {org}/{entry['name']}: ").strip()
    if "agent" in wanted:
        data["agent"] = _ask_agent(ask)
    if "approvers" in wanted:
        data["approvers"] = _ask_approvers(ask)
    return data


@dataclass(frozen=True)
class Draft:
    """
    The org file with the new entry, not written yet.

    ``name`` is the new repository's; ``text`` the whole file as it would be;
    ``org_file`` where it is written.
    """

    name: str
    text: str
    org_file: Path


def draft_entry(
    meta: Path,
    org: str,
    given: Given,
    *,
    run: Run,
    ask: Ask,
) -> Draft:
    """
    Return ``meta``'s org file with the new entry ``given`` and ``ask`` describe.

    Writes nothing: ``write_draft`` writes it once its screen was confirmed
    (second-round ruling 4 of #75).
    Without an org file, the first one is ``first_org_file``'s.
    Raises ValueError, before any question, for an ``--agent`` or ``--approver``
    other than the org file names (``_refuse_named``);
    for a name the org file lists,
    a kind outside the kinds, or content ``read_plan`` refuses.
    """
    org_file = meta / ORG_FILE
    before = org_file.read_text() if org_file.exists() else None
    data: dict[str, Any] = {}
    if before is not None:
        read_plan(org_file, org)
        data = _round_trip().load(before)
        _refuse_named(org_file, data, given)
    name = given.name or ask("name: ").strip()
    listed = [str(entry["name"]).lower() for entry in data.get("repos", [])]
    if name.lower() in listed:
        msg = f"{org_file} lists {name!r} already; status and apply act on it as it is"
        raise ValueError(msg)
    if before is None:
        data = first_org_file(org, meta, name, given, run=run, ask=ask)
    data["repos"].append(_new_entry(given, name, ask))
    if not data.get("agent"):
        data["agent"] = given.agent or _ask_agent(ask)
    if not data.get("approvers"):
        data["approvers"] = given.approvers or _ask_approvers(ask)
    out = io.StringIO()
    _round_trip().dump(data, out)
    draft = Draft(name, out.getvalue(), org_file)
    with tempfile.TemporaryDirectory(prefix="pandoscope-init-") as scratch:
        # Refused content is refused before it reaches the org file.
        read_plan(draft_file(draft, Path(scratch)), org)
        read_agent(draft_file(draft, Path(scratch)))
    return draft


def _refuse_named(org_file: Path, data: dict[str, Any], given: Given) -> None:
    """
    Refuse a flag for the agent or the approvers that ``org_file`` names otherwise.

    The file's value stands: the org's agent and approvers change in the
    org file, through a config pull request, never as a side effect of a new entry.
    A flag equal to the file's value changes nothing and is accepted
    (the approvers in any order).
    Raises ValueError naming the flag, the file's value and where to change it.
    """
    named_agent = data.get("agent")
    named_approvers = [str(login) for login in data.get("approvers") or []]
    refused = []
    if named_agent and given.agent and given.agent != named_agent:
        refused.append((f"--agent {given.agent}", "agent", str(named_agent)))
    if (
        named_approvers
        and given.approvers
        and sorted(given.approvers) != sorted(named_approvers)
    ):
        flags = " ".join(f"--approver {login}" for login in given.approvers)
        refused.append((flags, "approvers", ", ".join(named_approvers)))
    if refused:
        said = "; ".join(
            f"{flags} refused: {org_file} names {field} {value}, which stands"
            for flags, field, value in refused
        )
        msg = f"{said}; change it in {org_file} itself, in a config pull request"
        raise ValueError(msg)


def draft_file(draft: Draft, directory: Path) -> Path:
    """Write ``draft`` as an org file in ``directory``; return its path."""
    path = directory / ORG_FILE
    path.write_text(draft.text)
    return path


def write_draft(draft: Draft) -> None:
    """Write ``draft`` into the org file of the config checkout."""
    draft.org_file.write_text(draft.text)


def _round_trip() -> YAML:
    """
    Return the YAML that reads and writes the org file, keeping it as it was.

    Ruling 3 of #75 (2026-11-30): comments and order survive any edit.
    The indents are the org file's own: a list two spaces in, under its key
    (``blockyaml``, which the snapshots share).
    """
    found = block_yaml()
    found.preserve_quotes = True
    return found


def _new_entry(given: Given, name: str, ask: Ask) -> dict[str, object]:
    """
    Return the new repository's entry from ``given``, asking what it leaves open.

    A stamped entry names the template ref it is stamped at (point 5 of #97):
    ``given.template_ref``, else the default.
    Raises ValueError for a kind outside the kinds,
    and for a template ref given for a plain entry.
    """
    kind = given.kind or ask(f"kind ({', '.join(KINDS)}): ").strip()
    if kind not in KINDS:
        msg = f"kind={kind!r} is none of {KINDS}"
        raise ValueError(msg)
    if kind == "plain" and given.template_ref:
        msg = (
            f"--template-ref {given.template_ref} refused: a plain entry is not stamped"
        )
        raise ValueError(msg)
    entry: dict[str, object] = {"name": name, "kind": kind}
    if kind == "store":
        entry["store"] = given.store or ask(f"store ({', '.join(STORES)}): ").strip()
    entry["purpose"] = given.purpose or ask(f"purpose of {name}: ").strip()
    private = given.private
    if private is None:
        private = ask("private? [Y/n]: ").strip().lower() not in ("n", "no")
    if not private:
        entry["private"] = False
    if kind != "plain":
        entry["template_ref"] = given.template_ref or TEMPLATE_REF
    return entry


def _ask_agent(ask: Ask) -> str:
    return ask("agent login the org's sessions act as: ").strip()


def _ask_approvers(ask: Ask) -> list[str]:
    answer = ask("approvers (comma-separated logins): ")
    return [login.strip() for login in answer.split(",") if login.strip()]


def _kind(org: str, name: str, run: Run) -> dict[str, object]:
    """
    Return the kind, and a store's subtemplate, that ``org/name``'s stamp records.

    ``plain`` without an answers file; empty when the answers name no known kind.
    Raises what ``run`` raises for anything but an absent file.
    """
    try:
        out = run(["gh", "api", f"repos/{org}/{name}/contents/{ANSWERS_FILE}"], None)
    except RuntimeError as error:
        if "HTTP 404" not in str(error):
            raise
        return {"kind": "plain"}
    answers = yaml.safe_load(base64.b64decode(json.loads(out)["content"])) or {}
    subtemplate = answers.get("agentic_subtemplate")
    if subtemplate in STORES:
        return {"kind": "store", "store": subtemplate}
    kind = answers.get("agentic_project_kind")
    if subtemplate == "template" and kind in KINDS:
        return {"kind": kind}
    return {}
