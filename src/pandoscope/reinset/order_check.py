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
from pandoscope.reinset.worklist import WorkListError, fix_violations


def run_order_check(files: list[str]) -> int:
    """
    Validate each order file. Print every violation. Return 1 when any file fails.

    Each file is ``<waybill>/orders/<name>.yml``; the subject's shortcode
    comes from ``<waybill>/shortcodes.json``, and a file without it fails.
    A fix order that validates fails when its work list is empty,
    or when it names a review without findings (``worklist.fix_violations``),
    and fails as one that cannot be checked
    when a source of its work list cannot be read.
    """
    failed = 0
    for name in files:
        path = Path(name)
        waybill = path.resolve().parent.parent
        try:
            data = yaml.safe_load(path.read_text())
            shortcodes = load_shortcodes(find_shortcodes(waybill))
            violations = validate_order(data, path.stem, shortcodes)
            if not violations:
                violations = fix_violations(data, waybill)
        except (OSError, yaml.YAMLError, ShortcodeError, WorkListError) as error:
            print(f"{path}: cannot check: {error}")
            failed += 1
            continue
        if violations:
            failed += 1
            for violation in violations:
                print(f"{path}: {violation}")
        else:
            print(f"{path}: ok")
    return 1 if failed else 0
