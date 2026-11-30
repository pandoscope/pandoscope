"""Stamp the agentic-engineering-template scaffold into a directory."""

from __future__ import annotations

from importlib.metadata import version

TEMPLATE_URL = "https://github.com/pandoscope/agentic-engineering-template"
# The template ref a new repository is stamped at unless told otherwise:
# any ref git resolves. v5.1.0 seeds the README a fresh stamp's hooks need
# (agentic-engineering-template#342).
TEMPLATE_REF = "v5.1.0"


def parse_data(pairs: list[str]) -> dict[str, str]:
    """
    Parse ``KEY=VALUE`` answer pairs into copier data.

    Raises ValueError on a pair without ``=``.
    """
    data: dict[str, str] = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            msg = f"expected KEY=VALUE, got {pair!r}"
            raise ValueError(msg)
        data[key] = value
    return data


def copier_version() -> str:
    """Return the version of the copier that ``stamp`` runs."""
    return version("copier")


def stamp(
    directory: str,
    data: dict[str, str] | None = None,
    *,
    defaults: bool = False,
    vcs_ref: str | None = None,
) -> None:
    """Render the scaffold into ``directory`` via copier."""
    import copier

    copier.run_copy(
        src_path=TEMPLATE_URL,
        dst_path=directory,
        data=data or {},
        defaults=defaults,
        unsafe=True,
        vcs_ref=vcs_ref,
    )
