from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

# The template's commits as the fake template remote holds them:
# v5.0.2 is an annotated tag, and main is three commits past it.
TAG_OBJECT = "cdc98b2d5539c5d6f224c6b888273781e790ec14"
TAG_COMMIT = "6f1e0c9a4b2d8e7f3a5c1b9d0e2f4a6c8b0d1e3f"
MAIN_COMMIT = "1b77b88a2c4e6f8091a3b5c7d9e1f2a4b6c8d0e2"
# v5.1.0, the default ref, is a lightweight tag on its own commit.
V510_COMMIT = "ab" * 20
# The login the fake gh acts as, and how a dry run reports a repo it does not see.
CALLER = "principal"
UNSEEN = f"would create (not visible to {CALLER}: absent, or private and unreadable)"
TEMPLATE_REFS = {
    "refs/heads/main": MAIN_COMMIT,
    "refs/tags/v5.0.2": TAG_OBJECT,
    "refs/tags/v5.0.2^{}": TAG_COMMIT,
    "refs/tags/v5.1.0": V510_COMMIT,
}


class FakeRun:
    """
    Record every command; answer from a table keyed by the command's prefix.

    A prefix in ``errors`` raises RuntimeError with its message instead,
    as `forge.run` does for a command that exits non-zero,
    or the exception it maps to.
    """

    def __init__(
        self,
        answers: dict[tuple[str, ...], str] | None = None,
        errors: Mapping[tuple[str, ...], str | Exception] | None = None,
    ) -> None:
        self.calls: list[tuple[tuple[str, ...], Path | None]] = []
        self.answers = answers or {}
        self.errors = dict(errors or {})
        self.template_refs = dict(TEMPLATE_REFS)

    def __call__(self, cmd: Sequence[str], cwd: Path | None = None) -> str:
        self.calls.append((tuple(cmd), cwd))
        for prefix, message in self.errors.items():
            if tuple(cmd[: len(prefix)]) == prefix:
                if isinstance(message, Exception):
                    raise message
                raise RuntimeError(message)
        for prefix, out in self.answers.items():
            if tuple(cmd[: len(prefix)]) == prefix:
                return out
        if tuple(cmd[:3]) == ("gh", "api", "user"):
            return f"{CALLER}\n"
        if tuple(cmd) == ("gh", "api", "--include", "user"):
            headers = "HTTP/2.0 200 OK\nX-Oauth-Scopes: repo, workflow\n"
            return f'{headers}\n{{"login": "{CALLER}"}}'
        if tuple(cmd[:2]) == ("git", "ls-remote"):
            # As git does: every ref whose full name is one of the patterns.
            return "".join(
                f"{sha}\t{name}\n"
                for name, sha in self.template_refs.items()
                if name in cmd[3:]
            )
        if _repo_lookup(cmd):
            # Unless a table says otherwise, the fake forge is a new org.
            msg = f"command failed (exit 1): {' '.join(cmd)}"
            msg += "\nstderr: Not Found (HTTP 404)"
            raise RuntimeError(msg)
        return ""

    def commands(self) -> list[tuple[str, ...]]:
        return [cmd for cmd, _ in self.calls]


class FakeFetch:
    """Answer GitHub API requests from a table; an exception in the table is raised."""

    def __init__(
        self, answers: dict[tuple[str, str], bytes | BaseException] | None = None
    ) -> None:
        self.calls: list[tuple[str, str]] = []
        self.answers = answers or {}

    def __call__(self, method: str, url: str) -> bytes:
        self.calls.append((method, url))
        answer = self.answers.get((method, url), b"")
        if isinstance(answer, BaseException):
            raise answer
        return answer


def _repo_lookup(cmd: Sequence[str]) -> bool:
    """Whether ``cmd`` is the lookup ``gh api repos/<owner>/<name> --jq .name``."""
    return (
        tuple(cmd[:2]) == ("gh", "api")
        and len(cmd) == 5
        and cmd[2].startswith("repos/")
        and cmd[2].count("/") == 2
        and tuple(cmd[3:]) == ("--jq", ".name")
    )
