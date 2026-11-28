"""End-to-end test of the MCP server over the stdio transport.

Unlike the direct-call tests in ``test_validator.py``, this launches
``python -m src.server`` as a real subprocess, performs the MCP handshake and
invokes both tools through the protocol. That is the layer the client actually
sees, so it is where a tool signature or governance regression would surface.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_CSV = "data/sample_scenarios.csv"
TIMEOUT_SECONDS = 90


def _payload(result: Any) -> dict[str, Any]:
    """Extract a tool result as a dict from structured or text content."""
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict) and structured:
        return structured

    text = "".join(
        block.text for block in result.content if getattr(block, "type", None) == "text"
    )
    return json.loads(text)


async def _exercise_server() -> tuple[list[str], dict[str, Any], dict[str, Any]]:
    """Spawn the server, list its tools, and call each one."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "src.server"],
        cwd=str(REPO_ROOT),
    )

    async with (
        stdio_client(params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()

        validation = await session.call_tool(
            "validate_iamc_dataset", {"csv_path": SAMPLE_CSV}
        )
        query = await session.call_tool(
            "query_scenario_variable",
            {"csv_path": SAMPLE_CSV, "variable": "Emissions|CO2"},
        )

        return (
            [tool.name for tool in tools.tools],
            _payload(validation),
            _payload(query),
        )


def test_server_over_stdio_redacts_embargoed_rows() -> None:
    tool_names, validation, query = asyncio.run(
        asyncio.wait_for(_exercise_server(), timeout=TIMEOUT_SECONDS)
    )

    assert set(tool_names) == {"validate_iamc_dataset", "query_scenario_variable"}

    assert validation["valid"] is True
    assert validation["row_count"] == 2
    assert validation["redacted_embargoed_rows"] == 2
    assert set(validation["scenarios"]) == {"SSP1-1.9", "SSP2-Baseline"}

    assert list(query["scenarios"]) == ["SSP2-Baseline"]
    assert query["scenarios"]["SSP2-Baseline"]["max"] == 48900.0

    wire_payload = json.dumps({"validation": validation, "query": query})
    assert "SSP2-1.5C-Draft" not in wire_payload
    assert "SSP3-7.0-Unpublished" not in wire_payload
    assert "21000" not in wire_payload
    assert "2500" not in wire_payload


def test_server_reports_validation_errors_over_stdio() -> None:
    async def call_bad_path() -> Any:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "src.server"],
            cwd=str(REPO_ROOT),
        )
        async with (
            stdio_client(params) as (read_stream, write_stream),
            ClientSession(read_stream, write_stream) as session,
        ):
            await session.initialize()
            return await session.call_tool(
                "validate_iamc_dataset", {"csv_path": "data/does_not_exist.csv"}
            )

    result = asyncio.run(asyncio.wait_for(call_bad_path(), timeout=TIMEOUT_SECONDS))

    assert result.isError is True
    message = "".join(
        block.text for block in result.content if getattr(block, "type", None) == "text"
    )
    assert "does_not_exist.csv" in message


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
