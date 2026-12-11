"""
What the reconcilers converge an org on: its ``org.yml`` and pandoscope's defaults.

The org section of ``org.yml`` (``orgsection``) declares the variables and
secrets; the release bot's client ID and key and the board's URL are derived
from it. Settings, rulesets and the collaborators' ceiling are pandoscope's:

- every repository gets ``SETTINGS``;
- every repository gets the rulesets ``verified-signatures`` and
  ``protect-release-tags``; where the recorded protection is rulesets, every
  repository but those that take direct pushes also gets ``protect-main`` and
  ``require-ci-ok`` (``GATED``);
- on each private repository that carries ``SWITCH``, direct collaborators are
  held at ``MANAGED_ROLE`` (``synccollab``);
- the org's agent gets write on every repository, once it is an active member
  of the org (``synccollab``, ``orgagent``).

Each declaration is a ``orgconf.Rule``, as the plan and the drift read them;
its ``conf`` says where it comes from and its ``entry`` writes it in the
``kind|name|scope|value`` form.
"""

from __future__ import annotations

from pandoscope.org.orgconf import OrgConf, Rule
from pandoscope.org.orgsection import KEY_FILE, KEY_SECRET, RULESETS, OrgSection
from pandoscope.org.plan import Repo

# Where a declaration comes from, as a plan line names it.
ORG_SECTION = "org.yml org_settings"
OWN_SETTINGS = "pandoscope's settings"
OWN_RULESETS = "pandoscope's rulesets"
# The repository settings every repository gets, as the forge names them.
SETTINGS = (
    # Merge commits only, history unsquashed: the setting half of protect-main's
    # allowed merge methods, so the wrong button is not even shown.
    ("allow_merge_commit", "true"),
    ("allow_squash_merge", "false"),
    ("allow_rebase_merge", "false"),
    # Per-ticket branches make every head branch disposable.
    ("delete_branch_on_merge", "true"),
    # A session marks the pull request ready and CI carries it in.
    ("allow_auto_merge", "true"),
    # One place for docs and one board: the org's project, not a wiki or
    # repository-level projects.
    ("has_wiki", "false"),
    ("has_projects", "false"),
    ("has_issues", "true"),
)
# The rulesets every repository gets, and those that protect main.
EVERYWHERE = ("verified-signatures", "protect-release-tags")
GATED = ("protect-main", "require-ci-ok")
# The variable the bot-merge workflow reads, and the role people are held at
# on a private repository that carries it.
SWITCH = "BOT_MERGE_ENABLED"
MANAGED_ROLE = "triage"


def declared(
    org: str, section: OrgSection, plan: list[Repo], *, agent: str | None = None
) -> OrgConf:
    """
    Return what the reconcilers converge ``org`` on, from ``section`` and ``plan``.

    ``agent`` is the org file's agent, which gets write on every repository.

    The rulesets that protect main leave out the repositories of ``plan`` that
    take direct pushes, and are declared only where ``section`` records
    protection rulesets.
    """
    direct = [repo.name for repo in plan if repo.direct_pushes]
    gated = f"except:{','.join(direct)}" if direct else "all"
    rules = [
        Rule(OWN_SETTINGS, f"{key}|{value}|all", "setting", key, value, "all")
        for key, value in SETTINGS
    ]
    names = list(EVERYWHERE[:1])
    if section.protection == RULESETS:
        names += GATED
    names += EVERYWHERE[1:]
    for name in names:
        scope = gated if name in GATED else "all"
        rules.append(
            Rule(OWN_RULESETS, f"{name}|{scope}", "ruleset", name, name, scope)
        )
    rules += credentials(section)
    apps = [section.release_bot.slug] if section.release_bot.slug else []
    return OrgConf(org, rules, apps, SWITCH, MANAGED_ROLE, agent)


def credentials(section: OrgSection) -> list[Rule]:
    """
    Return the variables and secrets ``section`` declares, derived ones included.

    The release bot's client ID once the app exists, the board's URL once the
    board exists, every listed variable, the release bot's key, every listed
    secret; a secret's value is the file under the secrets directory holding it.
    """
    found = []
    bot = section.release_bot
    if bot.slug is not None:
        found.append(("var", "RELEASE_BOT_CLIENT_ID", "all", str(bot.client_id)))
    if section.board.url:
        found.append(("var", "PROJECT_BOARD_URL", "all", section.board.url))
    found += [("var", item.name, item.scope, item.value) for item in section.variables]
    if bot.slug is not None:
        found.append(("secret", KEY_SECRET, "all", KEY_FILE))
    found += [("secret", item.name, item.scope, item.file) for item in section.secrets]
    return [
        Rule(ORG_SECTION, f"{kind}|{name}|{scope}|{value}", kind, name, value, scope)
        for kind, name, scope, value in found
    ]


def private(plan: list[Repo]) -> tuple[str, ...]:
    """The repositories of ``plan`` its org file declares private."""
    return tuple(repo.name for repo in plan if repo.private)
