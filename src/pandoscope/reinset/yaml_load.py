"""YAML that the composer reads: every failure to load it is a ``yaml.YAMLError``."""

from __future__ import annotations

from typing import Any

import yaml


def load_yaml(text: str) -> Any:
    """
    Return the value that ``text`` holds, as ``yaml.safe_load`` does.

    Raises yaml.YAMLError when ``text`` does not parse,
    whatever the parser raised,
    and when the loader cannot build a value of it,
    whatever the loader raised; the message then names that exception.
    """
    loader = yaml.SafeLoader(text)
    try:
        try:
            node = loader.get_single_node()
        except (ValueError, OverflowError, RecursionError) as error:
            # DECISION:SCOPE — these count as no YAML
            # only while the text is parsed:
            # an escape past Unicode, brackets nested too deep.
            # Python 3.12 raises OverflowError for an escape from \U80000000 up.
            raise yaml.YAMLError(str(error)) from error
        if node is None:
            return None
        try:
            return loader.construct_document(node)
        except yaml.YAMLError:
            raise
        except Exception as error:
            # DECISION:SCOPE — every exception counts,
            # not only those that pandoscope#210 names.
            # The loader reads nothing but the parsed nodes here,
            # so what it raises comes from the text.
            msg = f"the loader cannot build a value: {type(error).__name__}: {error}"
            raise yaml.YAMLError(msg) from error
    finally:
        loader.dispose()
