"""
The GitHub App permissions ``org.yml`` may name for the release bot, and their levels.

Each name maps to the section and the label GitHub's app settings page shows it under,
so ``apply org`` can tell the owner where to set it.
Name and label authority: GitHub's "Choosing permissions for a GitHub App" docs
and the app's permissions settings page.
"""

from __future__ import annotations

# DECISION:SCOPE — the repository and organization permissions an org's release bot
# can use; account permissions never apply to an app the org owns.
# A name GitHub adds later passes the shape check with a warning,
# and apply org names it as it stands, until it is listed here.
REPOSITORY = "Repository permissions"
ORGANIZATION = "Organization permissions"
NAMES = {
    "actions": (REPOSITORY, "Actions"),
    "administration": (REPOSITORY, "Administration"),
    "checks": (REPOSITORY, "Checks"),
    "contents": (REPOSITORY, "Contents"),
    "deployments": (REPOSITORY, "Deployments"),
    "environments": (REPOSITORY, "Environments"),
    "issues": (REPOSITORY, "Issues"),
    "metadata": (REPOSITORY, "Metadata"),
    "packages": (REPOSITORY, "Packages"),
    "pages": (REPOSITORY, "Pages"),
    "pull_requests": (REPOSITORY, "Pull requests"),
    "repository_hooks": (REPOSITORY, "Webhooks"),
    "repository_projects": (REPOSITORY, "Projects"),
    "secret_scanning_alerts": (REPOSITORY, "Secret scanning alerts"),
    "secrets": (REPOSITORY, "Secrets"),
    "security_events": (REPOSITORY, "Code scanning alerts"),
    "statuses": (REPOSITORY, "Commit statuses"),
    "vulnerability_alerts": (REPOSITORY, "Dependabot alerts"),
    "workflows": (REPOSITORY, "Workflows"),
    "members": (ORGANIZATION, "Members"),
    "organization_administration": (ORGANIZATION, "Administration"),
    "organization_hooks": (ORGANIZATION, "Webhooks"),
    "organization_plan": (ORGANIZATION, "Plan"),
    "organization_projects": (ORGANIZATION, "Projects"),
    "organization_secrets": (ORGANIZATION, "Secrets"),
    "organization_self_hosted_runners": (ORGANIZATION, "Self-hosted runners"),
    "organization_user_blocking": (ORGANIZATION, "Blocking users"),
}
# The levels org.yml names, lowest first, and how the settings page shows each.
LEVELS = {"read": "Read-only", "write": "Read and write"}
# What a GitHub App may hold, lowest first: an app that holds admin holds write too.
RANK = {"read": 1, "write": 2, "admin": 3}


def setting(name: str, level: str) -> str:
    """
    Return how the settings page shows permission ``name`` at ``level``.

    For example ``Issues: Read and write (Repository permissions)``.
    Raises KeyError for a name outside ``NAMES`` or a level outside ``LEVELS``.
    """
    section, label = NAMES[name]
    return f"{label}: {LEVELS[level]} ({section})"
