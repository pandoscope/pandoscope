"""
The org section of the org file: what an org holds above its repositories.

``org.yml`` names it under ``org_settings``: the forge plan and the protection
of ``main`` chosen for it, the board, the release bot, the variables with their
values and scopes, and the secrets by name and scope, never their values.
One file holds everything a person edits; pandoscope's reconcilers converge the
org on it (``syncdecl``).
Format authority: ``parse_section``'s docstring.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ruamel.yaml.comments import CommentedMap

from pandoscope.org.apppermissions import LEVELS, NAMES
from pandoscope.org.orgconf import admits
from pandoscope.org.plan import Repo

SECTION_KEY = "org_settings"
SECTION_KEYS = (
    "plan",
    "protection",
    "board",
    "release_bot",
    "variables",
    "secrets",
)
# The plans the forge names in an org object, and how main can be protected.
FORGE_PLANS = ("free", "team", "enterprise")
FREE_PLAN = "free"
RULESETS = "rulesets"
MERGE_BOT = "merge-bot"
NO_PROTECTION = "none"
PROTECTIONS = (RULESETS, MERGE_BOT, NO_PROTECTION)
# What each protection means, as init org explains it.
PROTECTION_TEXT = {
    RULESETS: "rulesets protect main (a paid plan, or public repositories)",
    MERGE_BOT: "the merge-bot workflow merges once checks pass; on the free plan"
    " nothing on the forge holds main: the collaborator settings keep people"
    " at triage on private repositories (the collaborators reconciler), so only the"
    " bot and the org's owners can write to it",
    NO_PROTECTION: "main is knowingly not protected",
}
# The release bot's key and the variables derived from the section itself;
# a person never lists them.
KEY_SECRET = "RELEASE_BOT_PRIVATE_KEY"  # noqa: S105 - a secret's name, not its value
KEY_FILE = "RELEASE_BOT_PRIVATE_KEY.pem"
DERIVED = ("RELEASE_BOT_CLIENT_ID", "PROJECT_BOARD_URL", KEY_SECRET)
# A variable or secret name as the forge accepts it.
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,99}")
# Values go to gh on a command line: no quote, $, backtick, backslash, | or newline.
VALUE = re.compile(r"[^\"$`\\|\n]{0,1000}")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
CLIENT_ID = re.compile(r"[A-Za-z0-9.]+")
APP_NAME = re.compile(r"(?=[A-Za-z0-9-]{1,34}\Z)[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
BOARD_URL = re.compile(r"https://github\.com/orgs/[A-Za-z0-9-]+/projects/[0-9]+")
# The release bot's permissions a new org.yml starts with: what every stamped
# workflow that mints the bot's token needs, each with the reason init org
# writes beside it.
DEFAULT_PERMISSIONS = (
    ("actions", "read", "the merge bot reads the checks and runs of a pull request"),
    ("contents", "write", "merges, release tags and template updates"),
    ("issues", "write", "a merge closes the tickets its pull request names"),
    ("metadata", "read", "GitHub grants it to every app"),
    (
        "organization_projects",
        "write",
        "the board workflow adds items to the org's project",
    ),
    ("pull_requests", "write", "opens, labels and merges pull requests"),
    ("workflows", "write", "template updates change files under .github/workflows"),
)
# The secrets every stamped repository's workflows read, with their purpose.
DEFAULT_SECRETS = (
    ("LABELS_TOKEN", "a token with the repo scope, for the labels sync workflow"),
    (
        "PUSH_BLOCKLIST",
        "the leak denylist the ci-ok leaks job scans every pull request against:"
        " one line of |-separated entries",
    ),
    (
        "PROJECT_BOARD_TOKEN",
        "a token with organization Projects: write, for the add-to-project workflow",
    ),
)


@dataclass(frozen=True)
class Variable:
    """An Actions variable: its name, its value and the repositories it reaches."""

    name: str
    value: str
    scope: str = "all"


@dataclass(frozen=True)
class Secret:
    """
    An Actions secret by name and scope; its material is a file, never in the file.

    ``purpose`` says what the file holds, as ``init org`` prints it;
    ``stored`` names the file where it is not the secret's name.
    """

    name: str
    scope: str = "all"
    purpose: str = ""
    stored: str | None = None

    @property
    def file(self) -> str:
        """Return the file under the secrets directory that holds its material."""
        return self.stored or self.name


@dataclass(frozen=True)
class ReleaseBot:
    """
    The org's release-bot GitHub App: the wanted name; slug and ID once it exists.

    ``permissions`` maps each GitHub App permission the app holds to its level.
    """

    name: str
    slug: str | None = None
    client_id: str | None = None
    permissions: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Board:
    """The org's project board: a title until it exists, then its URL."""

    title: str
    url: str | None = None


@dataclass(frozen=True)
class OrgSection:
    """
    What ``org_settings`` declares.

    ``plan`` is the forge plan ``protection`` was chosen for.
    """

    plan: str
    protection: str
    board: Board
    release_bot: ReleaseBot
    variables: list[Variable] = field(default_factory=list)
    secrets: list[Secret] = field(default_factory=list)

    def all_secrets(self) -> list[Secret]:
        """Return the listed secrets, then the release bot's key once the app exists."""
        if self.release_bot.slug is None:
            return list(self.secrets)
        # The app-manifest flow keeps the key in KEY_FILE, not in a file named
        # after the secret (finding 8 of the second real run of #96: the org-level
        # secret was never set, its file looked missing).
        key = Secret(KEY_SECRET, "all", "the release bot's private key", KEY_FILE)
        return [*self.secrets, key]


def parse_section(path: Path, data: object) -> OrgSection:
    """
    Return the org section ``data`` of the org file at ``path``.

    The section holds these keys:

    - ``plan``: the forge plan the protection was chosen for: free, team or enterprise.
    - ``protection``: how ``main`` is protected: rulesets, merge-bot or none.
    - ``board``: ``title``, and ``url`` once the board exists.
    - ``release_bot``: ``name``, the app's wanted name;
      ``slug`` and ``client_id`` once it exists, both or neither;
      ``permissions``, a map from GitHub App permission name to level,
      ``read`` or ``write``; a name outside ``apppermissions.NAMES``
      passes with a warning on stderr.
    - ``variables``, optional: a list of ``name``, ``value`` and ``scope``
      (``all``, ``only:<repos>`` or ``except:<repos>``; ``all`` by default).
    - ``secrets``, optional: a list of ``name``, ``scope`` and ``purpose``;
      the material lies in the secrets directory, in a file named as the secret.

    Raises ValueError naming ``path`` and the offending value:
    a key missing or unknown, a plan or protection outside the lists,
    a name, value, slug, client ID or URL of the wrong shape,
    a permission level outside the list, no permission at all,
    a scope outside the grammar, a name listed twice,
    or a name the section derives itself (``DERIVED``).
    """
    where = f"{path}: {SECTION_KEY}"
    mapping = _mapping(where, data, required=("plan", "protection", "board"))
    unknown = [str(key) for key in mapping if key not in SECTION_KEYS]
    if unknown:
        msg = f"{where} has unknown keys {unknown}; expected some of {SECTION_KEYS}"
        raise ValueError(msg)
    plan = _choice(where, "plan", mapping["plan"], FORGE_PLANS)
    protection = _choice(where, "protection", mapping["protection"], PROTECTIONS)
    board = _mapping(f"{where}.board", mapping["board"], required=("title",))
    url = board.get("url")
    if url is not None:
        _shape(f"{where}.board", "url", url, BOARD_URL)
    bot = _mapping(
        f"{where}.release_bot", mapping.get("release_bot"), required=("name",)
    )
    _shape(f"{where}.release_bot", "name", bot["name"], APP_NAME)
    if ("slug" in bot) != ("client_id" in bot):
        msg = f"{where}.release_bot names slug and client_id together, or neither"
        raise ValueError(msg)
    if "slug" in bot:
        _shape(f"{where}.release_bot", "slug", bot["slug"], SLUG)
        _shape(f"{where}.release_bot", "client_id", bot["client_id"], CLIENT_ID)
    if "permissions" not in bot:
        msg = f"{where}.release_bot lacks permissions"
        raise ValueError(msg)
    permissions = _permissions(f"{where}.release_bot.permissions", bot["permissions"])
    variables = [_variable(where, item) for item in _list(where, mapping, "variables")]
    secrets = [_secret(where, item) for item in _list(where, mapping, "secrets")]
    names = [item.name for item in variables] + [item.name for item in secrets]
    twice = sorted({name for name in names if names.count(name) > 1})
    derived = sorted(name for name in names if name in DERIVED)
    if twice or derived:
        said = f"lists {twice} more than once" if twice else ""
        if derived:
            said += f"{'; ' if said else ''}lists {derived}, which it derives itself"
        msg = f"{where} {said}"
        raise ValueError(msg)
    return OrgSection(
        plan,
        protection,
        Board(str(board["title"]), url),
        ReleaseBot(bot["name"], bot.get("slug"), bot.get("client_id"), permissions),
        variables,
        secrets,
    )


def section_data(section: OrgSection) -> dict[str, Any]:
    """Return ``section`` as the mapping ``parse_section`` reads, defaults left out."""
    board: dict[str, Any] = {"title": section.board.title}
    if section.board.url:
        board["url"] = section.board.url
    bot: dict[str, Any] = {"name": section.release_bot.name}
    if section.release_bot.slug:
        bot["slug"] = section.release_bot.slug
        bot["client_id"] = section.release_bot.client_id
    bot["permissions"] = _commented(section.release_bot.permissions)
    return {
        "plan": section.plan,
        "protection": section.protection,
        "board": board,
        "release_bot": bot,
        "variables": [
            {"name": item.name, "value": item.value, "scope": item.scope}
            for item in section.variables
        ],
        "secrets": [
            {"name": item.name, "scope": item.scope, "purpose": item.purpose}
            for item in section.secrets
        ],
    }


def default_section(
    org: str,
    plan: list[Repo],
    *,
    forge_plan: str,
    protection: str,
    bot_name: str,
    board_url: str | None = None,
) -> OrgSection:
    """
    Return the org section a new org starts with, for its repo plan ``plan``.

    The merge bot's switch ``BOT_MERGE_ENABLED`` is scoped ``only:`` the repositories
    that take no direct pushes, unless ``protection`` is none: an ``except:`` scope
    computes its selection from the org's public repositories,
    and an all-private org has none.
    ``SESSION_MEMORY_REPO`` names the repository stamped from the session-memory
    subtemplate, when the plan has one.
    """
    gated = ",".join(repo.name for repo in plan if not repo.direct_pushes)
    variables = [Variable("LABELS_SYNC_ENABLED", "true")]
    sessions = [
        repo.name
        for repo in plan
        if repo.answers.get("agentic_subtemplate") == "session-memory"
    ]
    if sessions:
        variables.append(Variable("SESSION_MEMORY_REPO", f"{org}/{sessions[0]}"))
    if protection != NO_PROTECTION and gated:
        variables.append(Variable("BOT_MERGE_ENABLED", "true", f"only:{gated}"))
    return OrgSection(
        forge_plan,
        protection,
        Board(org, board_url),
        ReleaseBot(
            bot_name,
            permissions={name: level for name, level, _ in DEFAULT_PERMISSIONS},
        ),
        variables,
        [Secret(name, "all", purpose) for name, purpose in DEFAULT_SECRETS],
    )


def holds_rulesets(plan: str, *, private: bool) -> bool:
    """Return whether a repository under ``plan`` holds rulesets: public, or paid."""
    return not private or plan != FREE_PLAN


def _mapping(where: str, data: object, *, required: tuple[str, ...]) -> dict[Any, Any]:
    if not isinstance(data, dict):
        msg = f"{where} is {data!r}, not a mapping"
        raise ValueError(msg)
    missing = [key for key in required if key not in data]
    if missing:
        msg = f"{where} lacks {', '.join(missing)}"
        raise ValueError(msg)
    return data


def _list(where: str, mapping: dict[Any, Any], key: str) -> list[Any]:
    found = mapping.get(key) or []
    if not isinstance(found, list):
        msg = f"{where}.{key} is {found!r}, not a list"
        raise ValueError(msg)
    return found


def _choice(where: str, key: str, value: object, choices: tuple[str, ...]) -> str:
    if value not in choices:
        msg = f"{where} has {key}={value!r}; expected one of {choices}"
        raise ValueError(msg)
    return str(value)


def _shape(where: str, key: str, value: object, shape: re.Pattern[str]) -> None:
    if not isinstance(value, str) or not shape.fullmatch(value):
        msg = f"{where} has {key}={value!r}, which is not the shape it takes"
        raise ValueError(msg)


def _permissions(where: str, data: object) -> dict[str, str]:
    """Return the permissions map ``data``, each name and level checked."""
    if not isinstance(data, dict):
        msg = f"{where} is {data!r}, not a mapping"
        raise ValueError(msg)
    if not data:
        msg = f"{where} names no permission; expected some of {sorted(NAMES)}"
        raise ValueError(msg)
    for name, level in data.items():
        if level not in LEVELS:
            msg = f"{where} has {name}={level!r}; expected one of {tuple(LEVELS)}"
            raise ValueError(msg)
        if name not in NAMES:
            # DECISION:SCOPE — GitHub adds permissions faster than NAMES lists
            # them (#183): a name outside it is the owner's to get right.
            print(
                f"warning: {where} names {name!r}, whose label on GitHub's"
                " settings page pandoscope does not know; apply org names it"
                " as it stands",
                file=sys.stderr,
            )
    return {str(name): str(level) for name, level in data.items()}


# Where the permissions' lines start in org.yml: under org_settings.release_bot.
PERMISSIONS_INDENT = 6


def _commented(permissions: dict[str, str]) -> CommentedMap:
    """
    Return ``permissions`` with each default's reason as its line's comment.

    The comments line up two spaces after the longest line, as yamllint wants them.
    """
    reasons = {name: reason for name, _, reason in DEFAULT_PERMISSIONS}
    found = CommentedMap(permissions)
    widest = max(len(f"{name}: {level}") for name, level in permissions.items())
    column = PERMISSIONS_INDENT + widest + 2
    for name in permissions:
        if name in reasons:
            found.yaml_add_eol_comment(f"# {reasons[name]}", name, column=column)
    return found


def _scope(where: str, scope: object) -> str:
    if not isinstance(scope, str):
        msg = (
            f"{where} has scope={scope!r}; expected all, only:<repos> or except:<repos>"
        )
        raise ValueError(msg)
    try:
        admits(scope, "")
    except ValueError as error:
        msg = f"{where}: {error}"
        raise ValueError(msg) from error
    return scope


def _variable(where: str, item: object) -> Variable:
    found = _mapping(f"{where}.variables", item, required=("name", "value"))
    named = f"{where}.variables {found['name']!r}"
    _shape(named, "name", found["name"], NAME)
    value = found["value"]
    if isinstance(value, bool):
        value = str(value).lower()
    _shape(named, "value", str(value), VALUE)
    return Variable(found["name"], str(value), _scope(named, found.get("scope", "all")))


def _secret(where: str, item: object) -> Secret:
    found = _mapping(f"{where}.secrets", item, required=("name",))
    named = f"{where}.secrets {found['name']!r}"
    _shape(named, "name", found["name"], NAME)
    scope = _scope(named, found.get("scope", "all"))
    return Secret(found["name"], scope, str(found.get("purpose") or ""))
