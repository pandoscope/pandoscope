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


def run_order_check(files: list[str], waybill: Path | None = None) -> int:
    """
    Validate each order file. Print every violation. Return 1 when any file fails.

    Each file is ``<waybill>/orders/<name>.yml``; the subject's shortcode
    comes from ``<waybill>/shortcodes.json``, and a file without it fails.
    ``waybill``, when given, is the waybill checkout that the check reads
    for every file in its place, as ``order place`` gives it for a file
    in a scratch folder.
    A fix order that validates fails when its work list is empty,
    or when it names a review without findings (``worklist.fix_violations``),
    and fails as one that cannot be checked
    when a source of its work list cannot be read.
    """
    failed = 0
    for name in files:
        path = Path(name)
        checkout = path.resolve().parent.parent if waybill is None else waybill
        try:
            data = yaml.safe_load(path.read_text())
            shortcodes = load_shortcodes(find_shortcodes(checkout))
            violations = validate_order(data, path.stem, shortcodes)
            if not violations:
                violations = fix_violations(data, checkout)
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
