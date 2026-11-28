"""IAMC scenario validation and governance tooling.

Public API::

    from src.validator import load_and_validate, summarize_variable
"""

from __future__ import annotations

from src.validator import (
    KNOWN_VARIABLE_UNITS,
    REQUIRED_COLUMNS,
    load_and_validate,
    summarize_variable,
)

__all__ = [
    "KNOWN_VARIABLE_UNITS",
    "REQUIRED_COLUMNS",
    "load_and_validate",
    "summarize_variable",
]

__version__ = "0.1.0"
