"""Command-line interface for validating IAMC scenario datasets.

Usage::

    iamc-validate data/sample_scenarios.csv
    iamc-validate data/sample_scenarios.csv --variable "Emissions|CO2"

Output is JSON on stdout. Embargoed rows are redacted by default; the
``--allow-embargoed`` flag exists only for privileged local auditing and is
never available through the MCP tools.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import Any

from src.validator import load_and_validate, summarize_variable

__all__ = ["main"]


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser for the ``iamc-validate`` command."""
    parser = argparse.ArgumentParser(
        prog="iamc-validate",
        description=(
            "Validate an IPCC/IAMC climate scenario CSV and print a JSON "
            "summary. Embargoed/unpublished rows are redacted before the "
            "summary is computed."
        ),
    )
    parser.add_argument("csv_path", help="Path to the IAMC-formatted CSV file.")
    parser.add_argument(
        "--variable",
        metavar="NAME",
        help=(
            "Summarise a single variable (min/max/mean per scenario) instead "
            'of the whole dataset, e.g. "Emissions|CO2".'
        ),
    )
    parser.add_argument(
        "--allow-embargoed",
        action="store_true",
        help=(
            "PRIVILEGED: include embargoed rows. Intended for local auditing "
            "only; the MCP server never exposes this option."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``iamc-validate`` console script.

    Args:
        argv: Argument list; defaults to ``sys.argv[1:]``.

    Returns:
        ``0`` on success, ``1`` if the dataset fails validation.
    """
    args = build_parser().parse_args(argv)

    try:
        if args.variable:
            result: dict[str, Any] = summarize_variable(
                csv_path=args.csv_path,
                variable=args.variable,
                allow_embargoed=args.allow_embargoed,
            )
        else:
            result = load_and_validate(
                csv_path=args.csv_path, allow_embargoed=args.allow_embargoed
            )
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
