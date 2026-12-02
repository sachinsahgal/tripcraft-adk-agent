"""End-to-end integration test for the local TripCraft MCP server."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.asyncio
async def test_mcp_catalog_server_discovers_and_executes_tools() -> None:
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "tripcraft.tools.mcp_catalog_server"],
        cwd=str(REPO_ROOT),
    )
    async with (
        stdio_client(server_params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()

        tools_result = await session.list_tools()
        tool_names = {t.name for t in tools_result.tools}
        assert "get_destination_advisory" in tool_names
        assert "estimate_local_transit_budget" in tool_names

        # Valid destination advisory
        adv_resp = await session.call_tool("get_destination_advisory", {"destination": "Kyoto"})
        adv_data = json.loads(adv_resp.content[0].text)
        assert adv_data["status"] == "success"
        assert adv_data["advisory"]["destination"] == "Kyoto"
        assert adv_data["advisory"]["avg_daily_transit_usd"] == 14.0

        # Deterministic transit budget calculation
        transit_resp = await session.call_tool(
            "estimate_local_transit_budget", {"destination": "Lisbon", "days": 4}
        )
        transit_data = json.loads(transit_resp.content[0].text)
        assert transit_data["status"] == "success"
        assert transit_data["estimated_total_transit_usd"] == 40.0

        # Graceful error on unsupported destination
        err_resp = await session.call_tool("get_destination_advisory", {"destination": "Atlantis"})
        err_data = json.loads(err_resp.content[0].text)
        assert err_data["status"] == "not_found"
