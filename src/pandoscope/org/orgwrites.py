"""
The org-level writes of ``apply org``, each read back (rulings 3 to 5 of #96).

The release bot's slug and client ID and the board's URL go into ``org.yml``,
its comments and order kept. The org's board, its Actions variables and the
secrets it holds at org level go to the forge with the commands meta's
credentials sync uses (``scripts/lib/gh-credentials-org.sh``); each is read back,
so a value the forge drops is never DONE.
A secret whose file is empty is never written: its MISSING record says so, once.
A secret the org holds is replaced only from a file newer than the forge's copy
(``orgsecrets.newer``), through stdin as any secret.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from pandoscope.org import forge
from pandoscope.org.forge import Run
from pandoscope.org.member import ORG_FILE, SECRETS_DIR
from pandoscope.org.orgconf import admits
from pandoscope.org.orgsecrets import file_state, newer, replace_text
from pandoscope.org.orgsection import SECTION_KEY, OrgSection
from pandoscope.org.plan import Repo
from pandoscope.org.records import Record
from pandoscope.org.wizard import round_trip

# Writes a secret's material from its file through stdin, never on a command line.
SECRET_SET = 'exec gh secret set "$1" --org "$2" "${@:4}" < "$3"'  # noqa: S105
# What a secret replaced from a newer file desires: its record observes the
# forge's update time before the write.
REPLACED = "replaced"


def record_in_org_file(
    path: Path, *, bot: dict[str, Any] | None = None, board_url: str | None = None
) -> None:
    """
    Write the release bot's slug and client ID and the board's URL into ``path``.

    ``bot`` is the record ``releasebot.store_at`` returns; None leaves the bot as it is,
    as ``board_url`` None leaves the board. Comments and order survive
    (ruling 3 of #75).
    """
    yaml = round_trip()
    data = yaml.load(path.read_text())
    section = data[SECTION_KEY]
    if bot is not None:
        section["release_bot"]["slug"] = bot["slug"]
        section["release_bot"]["client_id"] = bot["client_id"]
    if board_url is not None:
        section["board"]["url"] = board_url
    out = io.StringIO()
    yaml.dump(data, out)
    path.write_text(out.getvalue())


def board(org: str, section: OrgSection, run: Run) -> tuple[str, Record]:
    """
    Make the org's board exist and recorded in PROJECT_BOARD_URL; return its URL.

    The board ``org.yml`` names by its URL, else the one the forge records or the
    org's only open project, else a new one titled after the org.
    The record is DONE; ``read_back`` makes it DRIFT where the forge did not take it.
    Raises what ``forge.ensure_board`` and ``forge.record_board`` raise.
    """
    url = section.board.url
    event = f"named in {ORG_FILE}"
    if url is None:
        found, event = forge.ensure_board(org, run, dry_run=False)
        url = str(found)
    said = forge.record_board(org, url, run, dry_run=False)
    return url, Record(f"{org} board", "DONE", f"{event} {url}; {said}", url)


def _unread(section: Any) -> bool:
    """Return whether ``section`` is the forge's refusal, not a listing."""
    return isinstance(section, dict) and "unreadable" in section


def _skipped(org: str, name: str, section: dict[str, Any]) -> Record:
    text = f"not written: the forge did not show them ({section['unreadable']})"
    return Record(f"{org} {name}", "UNREAD", text, grade="unknown")


def write_org_level(
    org: str,
    section: OrgSection,
    plan: list[Repo],
    live: dict[str, Any],
    meta: Path,
    run: Run,
    *,
    only: set[tuple[str, str]] | None = None,
) -> list[Record]:
    """
    Set each org-level variable and secret ``live`` lacks or holds otherwise.

    ``only`` names the variables and secrets to write, as ``("variables",
    name)`` and ``("secrets", name)``: the part of the plan the owner chose
    (``apply org --patch``). None writes each.

    A variable scoped ``all`` is visible to every repository; ``except:`` to the
    public repositories of ``plan`` it admits; ``only:`` lives on its repositories
    alone (their reconcile sets it). A secret the org holds already is replaced
    when its file is newer than the forge's copy (``orgsecrets.newer``), and else
    left as it is: its value cannot be compared, as the credentials sync leaves it.
    Returns one DONE record per write; reading back is ``read_back``'s.
    Raises what ``run`` raises.
    """
    records: list[Record] = []
    variables = live.get("variables") or {}
    secrets = live.get("secrets") or {}
    # A section the forge refused to show is never written over: a name missing
    # from a listing it did not give is unknown, not absent.
    if _unread(variables):
        records.append(_skipped(org, "variables", variables))
        variables = None
    if _unread(secrets):
        records.append(_skipped(org, "secrets", secrets))
        secrets = None
    wanted = dict(_declared(section)) if variables is not None else {}
    for name, (value, scope) in wanted.items():
        visibility = _visibility(scope, plan)
        if visibility is None or variables.get(name) == value:
            continue
        if only is not None and ("variables", name) not in only:
            continue
        cmd = ["gh", "variable", "set", name, "--org", org, "--body", value]
        run([*cmd, *visibility], None)
        records.append(Record(f"{org} variables {name}", "DONE", f"set to {value}"))
    for secret in section.all_secrets() if secrets is not None else []:
        visibility = _visibility(secret.scope, plan)
        path = meta / SECRETS_DIR / secret.file
        if visibility is None or file_state(path) != "filled":
            continue
        if only is not None and ("secrets", secret.name) not in only:
            continue
        held = secrets.get(secret.name)
        what = f"{org} secrets {secret.name}"
        if held is None:
            record = Record(what, "DONE", f"set from {path}")
        elif newer(path, held.get("updated_at")):
            # The forge's update time before the write: read_back sees it move.
            before = str(held["updated_at"])
            text = replace_text(path, done=True)
            record = Record(what, "DONE", text, REPLACED, before)
        else:
            continue
        args = [secret.name, org, str(path), *visibility]
        run(["bash", "-c", SECRET_SET, "gh-secret-set", *args], None)
        records.append(record)
    return records


def read_back(
    org: str, section: OrgSection, written: list[Record], after: dict[str, Any]
) -> list[Record]:
    """
    Return ``written`` as the forge holds it ``after`` the run: DONE, or DRIFT.

    A variable whose value the forge does not hold, or a secret it does not list,
    did not take (ruling 5 of #96): never DONE. Nor did a replaced secret whose
    update time the forge still names as before the write.
    """
    variables = after.get("variables") or {}
    secrets = after.get("secrets") or {}
    wanted = {name: value for name, (value, _) in _declared(section)}
    out = []
    for record in written:
        if record.what == f"{org} board":
            kind, name = "variables", "PROJECT_BOARD_URL"
            wanted[name] = str(record.desired)
        else:
            # The release bot's and the agent's records name no variable or secret.
            kind, name = (*record.what.split()[1:3], "", "")[:2]
        if kind == "variables" and variables.get(name) != wanted.get(name):
            held = variables.get(name, "absent")
            text = f"{record.text}; the forge holds {held} after the run: not taken"
            out.append(Record(record.what, "DRIFT", text, wanted.get(name), held))
        elif kind == "secrets" and name not in secrets:
            text = f"{record.text}; the forge lists no {name} after the run"
            out.append(Record(record.what, "DRIFT", text, "present", "absent"))
        elif (
            kind == "secrets"
            and record.desired == REPLACED
            and (str(secrets[name].get("updated_at")) == record.observed)
        ):
            text = (
                f"{record.text}; the forge's secret is still updated"
                f" {record.observed} after the run: not taken"
            )
            out.append(Record(record.what, "DRIFT", text, REPLACED, record.observed))
        else:
            out.append(record)
    return out


def _declared(section: OrgSection) -> list[tuple[str, tuple[str, str]]]:
    """The variables the org section declares, with their values and scopes."""
    found = [(item.name, (item.value, item.scope)) for item in section.variables]
    if section.release_bot.client_id:
        found.append(("RELEASE_BOT_CLIENT_ID", (section.release_bot.client_id, "all")))
    return found


def _visibility(scope: str, plan: list[Repo]) -> list[str] | None:
    """
    Return the visibility flags of an org-level copy for ``scope``; None for none.

    ``only:`` has no org-level copy; ``except:`` selects the public repositories it
    admits, and none when it admits none (an all-private org on the free plan).
    """
    if scope == "all":
        return ["--visibility", "all"]
    if scope.startswith("only:"):
        return None
    selected = selection(scope, plan)
    if not selected:
        return None
    return ["--visibility", "selected", "--repos", ",".join(selected)]


def selection(scope: str, plan: list[Repo]) -> list[str]:
    """
    Return the repositories of ``plan`` an org-level copy for ``scope`` names.

    ``except:`` names the public repositories it admits: an org-level copy does
    not reach a private one. ``all`` names none, as it reaches every repository;
    ``only:`` has no org-level copy.
    """
    if not scope.startswith("except:"):
        return []
    return [r.name for r in plan if not r.private and admits(scope, r.name)]
