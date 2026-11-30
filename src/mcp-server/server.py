#
# SPDX-License-Identifier: Apache-2.0
#
"""Hyperledger Cello MCP Server.

Read-only tools for querying the Cello API Engine. The tool definitions and
the queries behind them come from the copilot (``copilot.tools``), so the two
cannot drift. Authentication is a per-user API key sent as
``Authorization: Api-Key <key>``.
"""
import asyncio
import json
import os
import re
import sys
from pathlib import Path

import mcp.types as types
from mcp.server import Server
from mcp.server.stdio import stdio_server

# copilot.tools and copilot.client only need ``requests``, so the server
# reuses them straight from the api-engine source tree.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api-engine"))

from copilot.tools import (  # noqa: E402
    ToolContext,
    UnknownToolError,
    get_tools,
    run_tool,
)

CELLO_API_BASE = os.environ.get(
    "CELLO_API_BASE", "http://localhost:8080/api/v1"
)
# ApiKey.issue uses token_hex(6) and token_urlsafe(32).
API_KEY_PATTERN = re.compile(r"[0-9a-f]{12}\.[A-Za-z0-9_-]{43}")

server = Server("Cello")


def _json(data: dict) -> str:
    return json.dumps(data, indent=2)


@server.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name=t.name,
            description=t.description,
            inputSchema=t.input_schema,
        )
        for t in get_tools()
    ]


@server.call_tool()
async def handle_call_tool(name: str, arguments: dict | None):
    key = os.environ.get("CELLO_API_KEY", "") if name != "check_health" else ""
    if name != "check_health" and not key:
        result = {
            "ok": False,
            "error": "CELLO_API_KEY is not set",
            "hint": (
                "Create a key with POST /api/v1/api-keys and set "
                "CELLO_API_KEY in the MCP server environment."
            ),
        }
    elif key and not API_KEY_PATTERN.fullmatch(key):
        result = {
            "ok": False,
            "error": "CELLO_API_KEY is not a valid Cello API key",
        }
    else:
        context = ToolContext(
            auth_header=f"Api-Key {key}" if key else "",
            api_base=CELLO_API_BASE,
        )
        try:
            result = await asyncio.to_thread(
                run_tool, name, arguments or {}, context
            )
        except UnknownToolError:
            result = {"ok": False, "error": f"Unknown tool '{name}'"}
    return [types.TextContent(type="text", text=_json(result))]


async def main() -> None:
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    asyncio.run(main())
