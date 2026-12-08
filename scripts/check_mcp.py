"""Discover, inspect, or invoke one of the local business tools over MCP stdio."""
import argparse
import asyncio
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.mcp.client import MCPClient
from app.mcp.contracts import Failure, INPUTS


async def run(args):
    client = MCPClient()
    async with client:
        tools = await client.list_tools()
        if args.schema:
            value = (await client.get_tool_schema(args.schema)).model_dump(mode="json", by_alias=True, exclude_none=True)
        elif args.tool:
            start = perf_counter()
            result = await client.call_tool(args.tool, args.arguments)
            client.timings_ms["call_round_trip"] = round((perf_counter() - start) * 1000, 3)
            value = result.model_dump(mode="json", exclude_none=True)
        else:
            value = [tool.name for tool in tools]
    return {"result": value, "timings_ms": client.timings_ms, "session_closed": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="List tools (default)")
    mode.add_argument("--schema", choices=INPUTS)
    mode.add_argument("--tool", choices=INPUTS)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--args", dest="inline", help="JSON object")
    source.add_argument("--args-stdin", action="store_true", help="Read a JSON object from standard input")
    args = parser.parse_args()
    if (args.inline is not None or args.args_stdin) and not args.tool:
        parser.error("Tool arguments require --tool")
    try:
        args.arguments = json.loads(sys.stdin.read(16385) if args.args_stdin else args.inline or "{}")
        output = asyncio.run(run(args))
    except (ValueError, Failure) as exc:
        output = {"status": "FAILED", "error": exc.code if isinstance(exc, Failure) else "INVALID_ARGUMENTS"}
        print(json.dumps(output))
        return 1
    print(json.dumps(output, indent=2))
    result = output["result"]
    return int(isinstance(result, dict) and result.get("status") == "FAILED")


if __name__ == "__main__":
    raise SystemExit(main())

