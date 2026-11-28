"""MCP server exposing IAMC dataset validation and query tools.

The server is deliberately thin: every tool delegates to
:mod:`src.validator`, which owns validation and the embargo guardrail. This
keeps the governance boundary in one auditable place rather than duplicating
redaction logic in the transport layer.

Run locally with::

    python -m src.server
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from src.validator import load_and_validate, summarize_variable

__all__ = ["mcp", "query_scenario_variable", "validate_iamc_dataset"]

mcp: FastMCP = FastMCP("IAMC Scenario Validator")


@mcp.tool()
def validate_iamc_dataset(csv_path: str) -> dict[str, Any]:
    """Validate an IPCC/IAMC-formatted climate scenario CSV file.

    The file is checked for the required IAMC columns (``model``, ``scenario``,
    ``region``, ``variable``, ``unit``, ``embargoed``), at least one numeric
    year column, canonical units for known variables, and numeric year values
    without missing data.

    Data governance: rows flagged as embargoed or unpublished are always
    redacted before the summary is returned. Their scenario names, models and
    year values are therefore never exposed to the calling LLM, and only a
    ``redacted_embargoed_rows`` count reports that material was withheld. Use
    this tool rather than reading the CSV directly when feeding a model.

    Args:
        csv_path: Path to the IAMC-formatted CSV file to validate.

    Returns:
        A summary containing ``valid``, the sorted lists ``models``,
        ``scenarios``, ``regions`` and ``variables`` for released rows only,
        the released ``row_count``, and ``redacted_embargoed_rows``.

    Raises:
        ValueError: If the dataset is missing required columns, has no year
            column, uses an unexpected unit for a known variable, or contains
            non-numeric/missing year values.
    """
    return load_and_validate(csv_path=csv_path, allow_embargoed=False)


@mcp.tool()
def query_scenario_variable(csv_path: str, variable: str) -> dict[str, Any]:
    """Summarise one IAMC variable per scenario (min, max, mean).

    Statistics are computed across all year columns of the matching rows.
    Embargoed or unpublished scenarios are redacted before aggregation, so
    restricted scenario names and values are never returned to the LLM; only
    ``redacted_embargoed_rows`` indicates how many rows were withheld.

    Args:
        csv_path: Path to the IAMC-formatted CSV file.
        variable: Exact IAMC variable name, e.g. ``"Emissions|CO2"`` or
            ``"Primary Energy|Solar"``.

    Returns:
        A dict with ``variable``, its ``unit``, ``redacted_embargoed_rows``,
        the released ``row_count``, and ``scenarios`` mapping each released
        scenario name to ``min``, ``max``, ``mean``, ``n_values`` and the
        ``years`` covered.

    Raises:
        ValueError: If the dataset fails validation or the variable is absent.
    """
    return summarize_variable(
        csv_path=csv_path, variable=variable, allow_embargoed=False
    )


if __name__ == "__main__":
    mcp.run()
