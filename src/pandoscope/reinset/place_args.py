"""The flags of ``pandoscope order place``: one per field of the order schema."""

from __future__ import annotations

import argparse
from typing import Any


def add_place_parser(
    order_sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> argparse.ArgumentParser:
    """Add ``order place``, with a flag for each order field but ``id``."""
    return order_sub.add_parser("place", help="place a waybill order")


def fields_from_args(args: argparse.Namespace) -> dict[str, Any]:
    """
    Return the order's fields from the parsed flags of ``order place``.

    A field whose optional flag was not given is left out.
    Raises ValueError when a ``checkouts`` entry is not ``owner/repo=ref``.
    """
    raise NotImplementedError
