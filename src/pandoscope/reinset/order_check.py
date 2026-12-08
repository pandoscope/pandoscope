"""``pandoscope order check``: validate order files (pandoscope/waybill#1)."""

from __future__ import annotations

from pathlib import Path

import yaml

from pandoscope.reinset.order import (
    ShortcodeError,
    find_shortcodes,
    load_shortcodes,
    validate_order,
)


def run_order_check(files: list[str]) -> int:
    """
    Validate each order file. Print every violation. Return 1 when any file fails.

    Each file is ``<waybill>/orders/<name>.yml``; the subject's shortcode
    comes from ``<waybill>/shortcodes.json``, and a file without it fails.
    """
    failed = 0
    for name in files:
        path = Path(name)
        try:
            data = yaml.safe_load(path.read_text())
            shortcodes = load_shortcodes(find_shortcodes(path.resolve().parent.parent))
        except (OSError, yaml.YAMLError, ShortcodeError) as error:
            print(f"{path}: cannot check: {error}")
            failed += 1
            continue
        violations = validate_order(data, path.stem, shortcodes)
        if violations:
            failed += 1
            for violation in violations:
                print(f"{path}: {violation}")
        else:
            print(f"{path}: ok")
    return 1 if failed else 0
