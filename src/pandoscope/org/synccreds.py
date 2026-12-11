"""
The credentials reconciler: the org's Actions variables, secrets and app (#96).

GitHub Free does not expose org-level variables or secrets to private
repositories, so every private repository needs its own copy of each
credential; and a repository-level copy left behind silently shadows the
org's value. The reconciler copies the same value everywhere it belongs and
names every copy it did not make.

Each credential is declared once, with a scope: ``all`` lives at org level
and, on each private repository, as a copy; ``except:`` lives at org level
selected for every public repository but the listed ones, and as a copy on each
admitted private one; ``only:`` lives on its listed repositories alone.
A variable's value ``@adopt`` is taken from where it lives now: the org for
``all`` and ``except:``, the first listed repository for ``only:``.
The inventory is total: every variable and secret found anywhere is either
accounted for by a declaration or reported, never deleted unasked.
A secret's material is read only from its file in the secrets directory, by
``gh`` on stdin; its content never appears in a line. An empty file is no
material: uploading it would replace a working credential with nothing.
A secret that exists cannot have its content compared: it is replaced when
its file is newer than the forge's copy (``orgsecrets.newer``), and else left
as it is.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from pandoscope.org import syncgh
from pandoscope.org.orgconf import OrgConf, Rule
from pandoscope.org.syncreport import Report
from pandoscope.org.syncscope import Context, Listed, admits, kind, lists

ADOPT = "@adopt"


@dataclass
class Creds:
    """
    One credentials run: what it declares, what it covers, what it read.

    ``repos`` are the repositories the run covers; ``public`` every public
    repository of the listing, for the selection of an ``except:`` scope.
    ``want`` is the value each declared variable must have.
    ``org_converged`` says the org level is known good, which lets the run
    delete a public repository's shadowing copy.
    """

    conf: OrgConf
    ctx: Context
    report: Report
    repos: list[Listed] = field(default_factory=list)
    public: list[str] = field(default_factory=list)
    org_has: dict[str, str] = field(default_factory=dict)
    org_vis: dict[str, str] = field(default_factory=dict)
    org_vars_read: bool = False
    want: dict[str, str] = field(default_factory=dict)
    org_converged: bool = False

    @property
    def org(self) -> str:
        """The org the run converges."""
        return self.conf.org

    @property
    def narrowed(self) -> bool:
        """Whether the run is narrowed to some repositories."""
        return self.ctx.narrowed != "all"

    @property
    def rules(self) -> list[Rule]:
        """The declared variables and secrets, in declaration order."""
        return [rule for rule in self.conf.rules if rule.kind in ("var", "secret")]

    def declared(self, name: str) -> Rule | None:
        """Return the declaration of ``name``; None when nothing declares it."""
        return next((rule for rule in self.rules if rule.name == name), None)

    def needs_copy(self, repo: Listed, rule: Rule) -> bool:
        """
        Whether ``repo`` needs its own copy of ``rule``'s credential.

        An org-level copy does not reach a private repository, so a private one the
        scope admits needs its own; a public one is covered by the org copy unless
        an ``only:`` scope names it.
        """
        if kind(rule.scope) == "only":
            return admits(rule.scope, repo.name)
        return repo.private and admits(rule.scope, repo.name)

    def admitted_need(self, rule: Rule) -> bool:
        """Whether any repository of the run carries its own copy of ``rule``."""
        return any(self.needs_copy(repo, rule) for repo in self.repos)

    def secret_file(self, rule: Rule) -> Path | None:
        """Return the file holding ``rule``'s material; None when absent or empty."""
        if self.ctx.secrets is None:
            return None
        path = self.ctx.secrets / rule.value
        return path if path.is_file() and path.stat().st_size > 0 else None

    def selection(self, rule: Rule) -> list[str]:
        """The public repositories an ``except:`` scope selects; private get copies."""
        return [name for name in self.public if not lists(rule.scope, name)]

    def repo_vars(self, name: str) -> dict[str, str] | None:
        """Return the variables of repository ``name``; None after an UNREAD line."""
        found = syncgh.read(
            self.report,
            self.ctx.run,
            f"{name} variables",
            f"repos/{self.org}/{name}/actions/variables",
            "variables",
        )
        if found is None:
            return None
        return {item["name"]: str(item["value"]) for item in found}


def org_scoped(rule: Rule) -> bool:
    """Whether ``rule`` has an org-level copy: every scope but ``only:``."""
    return kind(rule.scope) != "only"
