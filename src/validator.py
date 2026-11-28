"""Validation helpers for IPCC/IAMC-formatted climate scenario datasets.

The IAMC (Integrated Assessment Modeling Consortium) tabular format stores one
time series per row, identified by ``model``, ``scenario``, ``region``,
``variable`` and ``unit`` columns, followed by one column per year.

This module provides two entry points:

* :func:`load_and_validate` -- structural validation plus a summary of the
  dataset.
* :func:`summarize_variable` -- min/max/mean statistics for a single variable,
  per scenario.

Both functions enforce a data-governance guardrail: rows flagged as
``embargoed`` are dropped *before* any summary is computed, so the names and
values of unpublished scenarios never leave the function.
"""

from __future__ import annotations

import re
from typing import Any, Final

import pandas as pd

__all__ = [
    "EMBARGOED_TRUTHY_VALUES",
    "KNOWN_VARIABLE_UNITS",
    "REQUIRED_COLUMNS",
    "load_and_validate",
    "summarize_variable",
]

#: Columns every IAMC dataset must provide.
REQUIRED_COLUMNS: Final[tuple[str, ...]] = (
    "model",
    "scenario",
    "region",
    "variable",
    "unit",
    "embargoed",
)

#: Canonical unit for each variable whose unit is unambiguous.
KNOWN_VARIABLE_UNITS: Final[dict[str, str]] = {
    "Emissions|CO2": "Mt CO2/yr",
    "Primary Energy|Solar": "EJ/yr",
}

#: Values of the ``embargoed`` column that mark a row as restricted.
#: Comparison is case-insensitive and whitespace-trimmed.
EMBARGOED_TRUTHY_VALUES: Final[frozenset[str]] = frozenset(
    {"true", "1", "yes", "y", "t"}
)

_YEAR_COLUMN_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d{4}$")


def _normalise_text_columns(frame: pd.DataFrame) -> pd.DataFrame:
    """Trim surrounding whitespace in the IAMC identifier columns.

    Args:
        frame: Raw dataframe read from disk.

    Returns:
        A copy of ``frame`` with text identifier columns trimmed (missing
        values become empty strings).
    """
    frame = frame.copy()
    for column in ("model", "scenario", "region", "variable", "unit"):
        if column in frame.columns:
            frame[column] = frame[column].astype("string").str.strip().fillna("")
    if "embargoed" in frame.columns:
        frame["embargoed"] = frame["embargoed"].astype("string").fillna("")
    return frame


def _year_columns(frame: pd.DataFrame) -> list[str]:
    """Return the year columns of an IAMC table, in file order.

    A year column is any column whose name is exactly four digits.

    Args:
        frame: IAMC dataframe.

    Returns:
        List of year column names, e.g. ``["2020", "2030", "2050"]``.
    """
    return [
        str(column)
        for column in frame.columns
        if _YEAR_COLUMN_PATTERN.match(str(column))
    ]


def _check_required_columns(frame: pd.DataFrame) -> None:
    """Raise ``ValueError`` if any required IAMC column is missing.

    Args:
        frame: IAMC dataframe to inspect.

    Raises:
        ValueError: If one or more required columns are absent.
    """
    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(
            f"Missing required IAMC column(s): {', '.join(missing)}. "
            f"Expected all of: {', '.join(REQUIRED_COLUMNS)}."
        )


def _validate_units(frame: pd.DataFrame) -> None:
    """Verify that known variables use their canonical unit.

    Only variables listed in :data:`KNOWN_VARIABLE_UNITS` are constrained; all
    other variables are accepted as-is. Error messages deliberately omit model
    and scenario names so that embargoed rows cannot leak through diagnostics.

    Args:
        frame: IAMC dataframe to inspect.

    Raises:
        ValueError: If a known variable has an unexpected unit.
    """
    problems: list[str] = []
    for variable, expected_unit in KNOWN_VARIABLE_UNITS.items():
        rows = frame.loc[frame["variable"] == variable]
        if rows.empty:
            continue
        observed = sorted(
            unit for unit in rows["unit"].unique() if str(unit) != expected_unit
        )
        if observed:
            problems.append(
                f"{variable!r} must use unit {expected_unit!r}, "
                f"found {', '.join(repr(unit) for unit in observed)}"
            )
    if problems:
        raise ValueError("Unit consistency check failed: " + "; ".join(problems) + ".")


def _validate_year_values(frame: pd.DataFrame, year_columns: list[str]) -> None:
    """Verify every year column is numeric and free of missing values.

    Args:
        frame: IAMC dataframe to inspect.
        year_columns: Year columns previously detected in ``frame``.

    Raises:
        ValueError: If a year column is non-numeric or contains NaN values.
    """
    problems: list[str] = []
    for column in year_columns:
        numeric = pd.to_numeric(frame[column], errors="coerce")
        invalid = int(numeric.isna().sum())
        if invalid:
            problems.append(f"column {column!r} has {invalid} missing/non-numeric value(s)")
    if problems:
        raise ValueError("Year value check failed: " + "; ".join(problems) + ".")


def _validate_structure(frame: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Run all structural checks and return the normalised frame.

    Args:
        frame: Raw dataframe read from disk.

    Returns:
        Tuple of the trimmed dataframe and its year columns.

    Raises:
        ValueError: If the schema, units or year values are invalid.
    """
    frame = _normalise_text_columns(frame)
    _check_required_columns(frame)

    year_columns = _year_columns(frame)
    if not year_columns:
        raise ValueError(
            "No numeric year column found. IAMC datasets require at least one "
            "column named after a four-digit year, e.g. '2030'."
        )

    _validate_units(frame)
    _validate_year_values(frame, year_columns)
    return frame, year_columns


def _embargo_mask(frame: pd.DataFrame) -> pd.Series:
    """Build a boolean mask marking embargoed rows.

    Args:
        frame: IAMC dataframe with an ``embargoed`` column.

    Returns:
        Boolean series that is ``True`` where the row is embargoed.
    """
    flags = frame["embargoed"].astype("string").str.strip().str.lower()
    return flags.isin(EMBARGOED_TRUTHY_VALUES).fillna(False).astype(bool)


def _apply_embargo_guardrail(
    frame: pd.DataFrame, allow_embargoed: bool
) -> tuple[pd.DataFrame, int]:
    """Drop embargoed rows unless the caller explicitly opted in.

    Args:
        frame: IAMC dataframe with an ``embargoed`` column.
        allow_embargoed: When ``True``, keep embargoed rows (privileged access).

    Returns:
        Tuple of the filterable dataframe and the number of redacted rows.
    """
    mask = _embargo_mask(frame)
    if allow_embargoed:
        return frame, int(mask.sum())
    return frame.loc[~mask], int(mask.sum())


def load_and_validate(csv_path: str, allow_embargoed: bool = False) -> dict[str, Any]:
    """Load an IAMC CSV, validate it, and summarise the released rows only.

    Validation covers the required IAMC identifier columns, the presence of at
    least one year column, unit consistency for known variables, and numeric,
    non-missing year values.

    The governance guardrail is applied *before* the summary is computed: with
    the default ``allow_embargoed=False`` every row whose ``embargoed`` flag is
    truthy (case-insensitive) is dropped first, so restricted scenario names
    and values never appear in the returned summary.

    Args:
        csv_path: Path to the IAMC-formatted CSV file.
        allow_embargoed: Set to ``True`` only for privileged callers that are
            permitted to see embargoed rows.

    Returns:
        A summary dict with ``valid`` (``True`` for a passing dataset),
        ``models``, ``scenarios``, ``regions``, ``variables`` (each a sorted
        list of unique values among released rows), ``row_count`` (released
        rows) and ``redacted_embargoed_rows`` (number of rows withheld).

    Raises:
        ValueError: If the dataset fails structural validation.
        FileNotFoundError: If ``csv_path`` does not exist.
    """
    raw = pd.read_csv(csv_path)
    frame, _ = _validate_structure(raw)
    released, redacted = _apply_embargo_guardrail(frame, allow_embargoed)

    return {
        "valid": True,
        "models": sorted(released["model"].unique().tolist()),
        "scenarios": sorted(released["scenario"].unique().tolist()),
        "regions": sorted(released["region"].unique().tolist()),
        "variables": sorted(released["variable"].unique().tolist()),
        "row_count": int(len(released)),
        "redacted_embargoed_rows": redacted,
    }


def summarize_variable(
    csv_path: str, variable: str, allow_embargoed: bool = False
) -> dict[str, Any]:
    """Summarise min/max/mean year values for one variable, per scenario.

    Statistics are computed across all year columns of the matching rows. The
    governance guardrail is applied before aggregation, so embargoed scenarios
    are absent from the result unless ``allow_embargoed=True``.

    Args:
        csv_path: Path to the IAMC-formatted CSV file.
        variable: Exact IAMC variable name to summarise, e.g.
            ``"Emissions|CO2"``.
        allow_embargoed: Set to ``True`` only for privileged callers that are
            permitted to see embargoed rows.

    Returns:
        A dict with ``variable``, ``unit``, ``redacted_embargoed_rows``,
        ``row_count`` and ``scenarios``: a mapping of scenario name to
        ``{"min", "max", "mean", "n_values", "years"}``, each value computed
        over that scenario's year columns.

    Raises:
        ValueError: If the dataset fails validation or ``variable`` is absent.
        FileNotFoundError: If ``csv_path`` does not exist.
    """
    raw = pd.read_csv(csv_path)
    frame, year_columns = _validate_structure(raw)

    matches = frame.loc[frame["variable"] == variable]
    if matches.empty:
        raise ValueError(f"Variable {variable!r} not found in {csv_path!r}.")

    released, redacted = _apply_embargo_guardrail(matches, allow_embargoed)
    released = released.copy()
    released[year_columns] = released[year_columns].apply(pd.to_numeric, errors="raise")

    scenarios: dict[str, dict[str, Any]] = {}
    for scenario, rows in released.groupby("scenario", sort=True):
        values = rows[year_columns].to_numpy(dtype="float64").ravel()
        scenarios[str(scenario)] = {
            "min": float(values.min()),
            "max": float(values.max()),
            "mean": float(values.mean()),
            "n_values": int(values.size),
            "years": year_columns,
        }

    units = sorted(released["unit"].unique().tolist())
    return {
        "variable": variable,
        "unit": units[0] if len(units) == 1 else units,
        "redacted_embargoed_rows": redacted,
        "row_count": int(len(released)),
        "scenarios": scenarios,
    }
