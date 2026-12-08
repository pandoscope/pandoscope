"""
The rulesets pandoscope places, as the bodies the forge takes (#96).

Each is the JSON one would PUT, matched to a live ruleset by its ``name``.
Which repositories get which is ``syncdecl``'s.
"""

from __future__ import annotations

from typing import Any

DEFAULT_BRANCH = {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}

# Every branch, every repository: commits must carry verified signatures.
# Safe because every bot the template ships commits through the API,
# so its commits arrive verified.
VERIFIED_SIGNATURES: dict[str, Any] = {
    "name": "verified-signatures",
    "target": "branch",
    "enforcement": "active",
    "conditions": {"ref_name": {"include": ["~ALL"], "exclude": []}},
    "rules": [{"type": "required_signatures"}],
    "bypass_actors": [],
}

# The default branch's protection; signatures live in verified-signatures.
# No forge-side review count: the ci-ok gate's merge approval job is the human
# approval, one mechanism on every forge. The merge methods are the ruleset half
# of the merge settings (``syncdecl.SETTINGS``): merge commits only.
PROTECT_MAIN: dict[str, Any] = {
    "name": "protect-main",
    "target": "branch",
    "enforcement": "active",
    "conditions": DEFAULT_BRANCH,
    "rules": [
        {"type": "creation"},
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {
            "type": "pull_request",
            "parameters": {
                "allowed_merge_methods": ["merge"],
                "dismiss_stale_reviews_on_push": True,
                "dismissal_restriction": {"allowed_actors": [], "enabled": False},
                "require_code_owner_review": True,
                "require_last_push_approval": False,
                "required_approving_review_count": 0,
                "required_review_thread_resolution": True,
                "required_reviewers": [],
            },
        },
    ],
    "bypass_actors": [],
}

# The uniform CI gate: a merge into the default branch requires the one
# aggregate check every repository stamped from the template exposes.
# Beside protect-main rather than in it: one body cannot be present in some
# repositories and absent in others.
REQUIRE_CI_OK: dict[str, Any] = {
    "name": "require-ci-ok",
    "target": "branch",
    "enforcement": "active",
    "conditions": DEFAULT_BRANCH,
    "rules": [
        {
            "type": "required_status_checks",
            "parameters": {
                "strict_required_status_checks_policy": False,
                "do_not_enforce_on_create": False,
                "required_status_checks": [{"context": "ci-ok"}],
            },
        }
    ],
    "bypass_actors": [],
}

# Release tags are history: changelogs and compare links dereference v* forever,
# so a moved or deleted tag rewrites what every consumer believes it shipped.
# Update and deletion only: the release bot creates a new v* tag per release.
PROTECT_RELEASE_TAGS: dict[str, Any] = {
    "name": "protect-release-tags",
    "target": "tag",
    "enforcement": "active",
    "conditions": {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}},
    "rules": [{"type": "update"}, {"type": "deletion"}],
    "bypass_actors": [],
}

BODIES: dict[str, dict[str, Any]] = {
    body["name"]: body
    for body in (VERIFIED_SIGNATURES, PROTECT_MAIN, REQUIRE_CI_OK, PROTECT_RELEASE_TAGS)
}
