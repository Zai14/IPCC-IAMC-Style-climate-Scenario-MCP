"""Tests for IAMC validation, embargo governance, and the MCP tool layer."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.server import query_scenario_variable, validate_iamc_dataset
from src.validator import load_and_validate, summarize_variable

SAMPLE_CSV = Path(__file__).resolve().parents[1] / "data" / "sample_scenarios.csv"

DRAFT_SCENARIO = "SSP2-1.5C-Draft"
UNPUBLISHED_SCENARIO = "SSP3-7.0-Unpublished"

HEADER = "model,scenario,region,variable,unit,embargoed,2020,2030,2050\n"


def write_csv(tmp_path: Path, body: str, name: str = "scenarios.csv") -> Path:
    """Write a CSV file under ``tmp_path`` and return its path."""
    path = tmp_path / name
    path.write_text(HEADER + body, encoding="utf-8")
    return path


@pytest.fixture
def sample_csv() -> Path:
    """Path to the bundled IAMC sample dataset."""
    assert SAMPLE_CSV.is_file(), f"missing sample dataset: {SAMPLE_CSV}"
    return SAMPLE_CSV


class TestLoadAndValidate:
    """Structural validation and summary behaviour on the sample dataset."""

    def test_default_redacts_embargoed_rows(self, sample_csv: Path) -> None:
        summary = load_and_validate(str(sample_csv))

        assert summary["valid"] is True
        assert summary["redacted_embargoed_rows"] == 2
        assert summary["row_count"] == 2
        assert summary["regions"] == ["World"]
        assert summary["variables"] == ["Emissions|CO2", "Primary Energy|Solar"]
        assert summary["scenarios"] == ["SSP1-1.9", "SSP2-Baseline"]
        assert summary["models"] == ["MESSAGEix-GLOBIOM 1.1", "REMIND-MAgPIE 3.0"]

    def test_embargoed_names_never_appear_in_default_summary(
        self, sample_csv: Path
    ) -> None:
        summary = load_and_validate(str(sample_csv))

        assert DRAFT_SCENARIO not in summary["scenarios"]
        assert UNPUBLISHED_SCENARIO not in summary["scenarios"]
        serialised = json.dumps(summary)
        assert DRAFT_SCENARIO not in serialised
        assert UNPUBLISHED_SCENARIO not in serialised
        assert "Europe" not in summary["regions"]

    def test_allow_embargoed_returns_all_rows(self, sample_csv: Path) -> None:
        summary = load_and_validate(str(sample_csv), allow_embargoed=True)

        assert summary["valid"] is True
        assert summary["row_count"] == 4
        assert summary["redacted_embargoed_rows"] == 2
        assert summary["scenarios"] == [
            "SSP1-1.9",
            DRAFT_SCENARIO,
            "SSP2-Baseline",
            UNPUBLISHED_SCENARIO,
        ]
        assert "Europe" in summary["regions"]

    def test_missing_required_column_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "missing.csv"
        path.write_text(
            "model,scenario,region,variable,unit,2020,2030\n"
            "A,S,World,Emissions|CO2,Mt CO2/yr,1,2\n",
            encoding="utf-8",
        )

        with pytest.raises(ValueError, match="embargoed"):
            load_and_validate(str(path))

    def test_missing_entire_identifier_column_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "no_region.csv"
        path.write_text(
            "model,scenario,variable,unit,embargoed,2030\n"
            "A,S,Emissions|CO2,Mt CO2/yr,false,1\n",
            encoding="utf-8",
        )

        with pytest.raises(ValueError, match="region"):
            load_and_validate(str(path))

    def test_wrong_unit_for_known_variable_raises(self, tmp_path: Path) -> None:
        path = write_csv(
            tmp_path,
            "A,S,World,Emissions|CO2,kt CO2/yr,false,100,200,300\n",
        )

        with pytest.raises(ValueError, match="Mt CO2/yr"):
            load_and_validate(str(path))

    def test_non_numeric_year_value_raises(self, tmp_path: Path) -> None:
        path = write_csv(
            tmp_path,
            "A,S,World,Emissions|CO2,Mt CO2/yr,false,100,not-a-number,300\n",
        )

        with pytest.raises(ValueError, match="2030"):
            load_and_validate(str(path))

    def test_missing_year_value_raises(self, tmp_path: Path) -> None:
        path = write_csv(
            tmp_path,
            "A,S,World,Emissions|CO2,Mt CO2/yr,false,100,,300\n",
        )

        with pytest.raises(ValueError, match="2030"):
            load_and_validate(str(path))

    def test_no_year_column_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "no_years.csv"
        path.write_text(
            "model,scenario,region,variable,unit,embargoed\n"
            "A,S,World,Emissions|CO2,Mt CO2/yr,false\n",
            encoding="utf-8",
        )

        with pytest.raises(ValueError, match="year"):
            load_and_validate(str(path))


class TestSummarizeVariable:
    """Per-scenario statistics and embargo handling."""

    def test_default_excludes_embargoed_scenarios(self, sample_csv: Path) -> None:
        result = summarize_variable(str(sample_csv), "Emissions|CO2")

        assert result["variable"] == "Emissions|CO2"
        assert result["unit"] == "Mt CO2/yr"
        assert result["redacted_embargoed_rows"] == 2
        assert result["row_count"] == 1
        assert list(result["scenarios"]) == ["SSP2-Baseline"]

        stats = result["scenarios"]["SSP2-Baseline"]
        assert stats["min"] == pytest.approx(36500.0)
        assert stats["max"] == pytest.approx(48900.0)
        assert stats["mean"] == pytest.approx(42200.0)
        assert stats["n_values"] == 3
        assert stats["years"] == ["2020", "2030", "2050"]

    def test_allow_embargoed_includes_restricted_scenarios(
        self, sample_csv: Path
    ) -> None:
        result = summarize_variable(
            str(sample_csv), "Emissions|CO2", allow_embargoed=True
        )

        assert result["row_count"] == 3
        assert set(result["scenarios"]) == {
            "SSP2-Baseline",
            DRAFT_SCENARIO,
            UNPUBLISHED_SCENARIO,
        }
        assert result["scenarios"][DRAFT_SCENARIO]["min"] == pytest.approx(2500.0)

    def test_embargoed_scenario_absent_from_serialised_output(
        self, sample_csv: Path
    ) -> None:
        result = summarize_variable(str(sample_csv), "Emissions|CO2")

        serialised = json.dumps(result)
        assert DRAFT_SCENARIO not in serialised
        assert UNPUBLISHED_SCENARIO not in serialised
        # Values unique to the redacted draft row must not survive either.
        assert "21000" not in serialised
        assert "2500" not in serialised

    def test_unknown_variable_raises(self, sample_csv: Path) -> None:
        with pytest.raises(ValueError, match="Emissions\\|CH4"):
            summarize_variable(str(sample_csv), "Emissions|CH4")


class TestMcpTools:
    """The MCP tool wrappers must delegate and preserve redaction."""

    def test_validate_tool_matches_validator(self, sample_csv: Path) -> None:
        tool_result = validate_iamc_dataset(str(sample_csv))
        direct_result = load_and_validate(csv_path=str(sample_csv))

        assert tool_result == direct_result
        assert tool_result["valid"] is True
        assert tool_result["row_count"] == 2
        assert tool_result["redacted_embargoed_rows"] == 2

    def test_validate_tool_never_leaks_embargoed_names(self, sample_csv: Path) -> None:
        payload = json.dumps(validate_iamc_dataset(str(sample_csv)))

        assert DRAFT_SCENARIO not in payload
        assert UNPUBLISHED_SCENARIO not in payload

    def test_query_tool_matches_validator(self, sample_csv: Path) -> None:
        tool_result = query_scenario_variable(str(sample_csv), "Emissions|CO2")
        direct_result = summarize_variable(
            csv_path=str(sample_csv), variable="Emissions|CO2"
        )

        assert tool_result == direct_result
        assert list(tool_result["scenarios"]) == ["SSP2-Baseline"]

    def test_query_tool_never_leaks_embargoed_names(self, sample_csv: Path) -> None:
        payload = json.dumps(query_scenario_variable(str(sample_csv), "Emissions|CO2"))

        assert DRAFT_SCENARIO not in payload
        assert UNPUBLISHED_SCENARIO not in payload
        # Values unique to the redacted draft row must not survive either.
        assert "21000" not in payload
        assert "2500" not in payload

    def test_tools_are_registered_with_fastmcp(self) -> None:
        import asyncio

        from src.server import mcp

        tools = asyncio.run(mcp.list_tools())
        assert {tool.name for tool in tools} == {
            "validate_iamc_dataset",
            "query_scenario_variable",
        }
