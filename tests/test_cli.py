"""Tests for the ``iamc-validate`` command-line interface."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.cli import main

SAMPLE_CSV = Path(__file__).resolve().parents[1] / "data" / "sample_scenarios.csv"


def test_cli_default_redacts_embargoed(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(SAMPLE_CSV)]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["valid"] is True
    assert payload["row_count"] == 2
    assert payload["redacted_embargoed_rows"] == 2
    assert "SSP2-1.5C-Draft" not in payload["scenarios"]


def test_cli_variable_flag(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main([str(SAMPLE_CSV), "--variable", "Primary Energy|Solar"])

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["variable"] == "Primary Energy|Solar"
    assert payload["unit"] == "EJ/yr"
    assert list(payload["scenarios"]) == ["SSP1-1.9"]
    assert payload["scenarios"]["SSP1-1.9"]["max"] == pytest.approx(115.0)


def test_cli_allow_embargoed_is_opt_in(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(SAMPLE_CSV), "--allow-embargoed"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["row_count"] == 4
    assert "SSP2-1.5C-Draft" in payload["scenarios"]


def test_cli_reports_validation_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "broken.csv"
    path.write_text(
        "model,scenario,region,variable,unit,embargoed,2030\n"
        "A,S,World,Emissions|CO2,kt CO2/yr,false,1\n",
        encoding="utf-8",
    )

    assert main([str(path)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error:")
    assert "Mt CO2/yr" in captured.err


def test_cli_missing_file_exits_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path / "absent.csv")]) == 1
    assert capsys.readouterr().err.startswith("error:")
