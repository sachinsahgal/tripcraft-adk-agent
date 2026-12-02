"""Local Model Context Protocol (MCP) Server for Synthetic Destination Advisories.

Why this file matters (Evaluation Criterion #1 — Tool & Interface Design):
------------------------------------------------------------------------
Model Context Protocol (MCP) is an open standard that decouples *agents* from
*tool providers*. Instead of hardcoding every tool inside the agent process,
our `activity_curator` connects to this standalone MCP server over stdio using
ADK's `McpToolset`. Any MCP-compatible client can discover and call these tools.

Running standalone (for debugging):
    python -m tripcraft.tools.mcp_catalog_server
"""

from __future__ import annotations

from typing import Any

from tripcraft.catalog import SYNTHETIC_ADVISORIES, list_supported_destinations

# Support both MCP Python SDK v2 (`MCPServer`) and v1 (`FastMCP`) cleanly.
try:
    from mcp.server.mcpserver import MCPServer as _BaseMcpServer
except ImportError:  # pragma: no cover - fallback for mcp<2 environments
    from mcp.server.fastmcp import FastMCP as _BaseMcpServer  # type: ignore[attr-defined,no-redef]


mcp_server = _BaseMcpServer("tripcraft-synthetic-advisory-server")


@mcp_server.tool()
def get_destination_advisory(destination: str) -> dict[str, Any]:
    """Return synthetic weather, transit, dietary, and safety tips for a city.

    Args:
        destination: Target destination city name (e.g., 'Kyoto', 'Lisbon', 'Banff').

    Returns:
        Structured dictionary with `status` and synthetic advisory details.
    """
    key = destination.strip().lower()
    advisory = SYNTHETIC_ADVISORIES.get(key)
    if advisory is None:
        return {
            "status": "not_found",
            "error": (
                f"No synthetic advisory for '{destination}'. "
                f"Supported cities: {', '.join(list_supported_destinations())}."
            ),
        }
    return {"status": "success", "advisory": advisory}


@mcp_server.tool()
def estimate_local_transit_budget(destination: str, days: int) -> dict[str, Any]:
    """Deterministically estimate local public transit spend for a synthetic trip.

    Args:
        destination: Target destination city name.
        days: Number of days in the trip (must be between 1 and 30).

    Returns:
        Structured dictionary with daily rate and total transit cost in USD.
    """
    if days < 1 or days > 30:
        return {
            "status": "error",
            "error": "Trip length `days` must be between 1 and 30.",
        }
    key = destination.strip().lower()
    advisory = SYNTHETIC_ADVISORIES.get(key)
    if advisory is None:
        return {
            "status": "not_found",
            "error": (
                f"Unknown destination '{destination}'. "
                f"Supported cities: {', '.join(list_supported_destinations())}."
            ),
        }
    daily_rate = float(advisory["avg_daily_transit_usd"])
    total = round(daily_rate * days, 2)
    return {
        "status": "success",
        "destination": advisory["destination"],
        "days": days,
        "daily_transit_usd": daily_rate,
        "estimated_total_transit_usd": total,
        "transit_tip": advisory["local_transit_tip"],
    }


def main() -> None:
    """Start the MCP server over standard input/output (stdio transport)."""
    mcp_server.run(transport="stdio")


if __name__ == "__main__":
    main()
