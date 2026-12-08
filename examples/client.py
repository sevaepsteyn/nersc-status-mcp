"""Call nersc-status-mcp from Python without an LLM, e.g. for a cron job or a dashboard.

    uv run python examples/client.py               # starts the server over stdio
    uv run python examples/client.py http://127.0.0.1:8000/mcp   # or talks to a running HTTP server
"""

from __future__ import annotations

import asyncio
import sys

from fastmcp import Client
from fastmcp.client.transports import StdioTransport


async def main(target: str | None) -> None:
    transport = target or StdioTransport(command="uv", args=["run", "nersc-status-mcp", "--log-level", "WARNING"])
    async with Client(transport) as c:
        overview = (await c.call_tool("nersc_status_overview", {"facility": "nersc"})).structured_content
        nersc = overview["facilities"][0]
        print(f"NERSC as of {overview['as_of']}: {nersc['systems_by_status']}")
        for s in nersc["not_up"]:
            print(f"  not up: {s['name']} ({s['status']})")
        for name in nersc["up_but_outage_active"]:
            print(f"  reports up, but has an active outage: {name}")
        for o in nersc["outages_now"]:
            print(f"  now: {', '.join(o['systems'])}: {o['title']} ({o['when']})")
        for o in nersc["next_maintenance"]:
            print(f"  next: {', '.join(o['systems'])}: {o['title']} ({o['when']})")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else None))
