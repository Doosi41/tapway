"""Use Hermes itself as the MCP client, without allocating language-model weights."""

import json
import sys

from tools.mcp_tool import (
    discover_mcp_tools,
    mcp_prefixed_tool_name,
    shutdown_mcp_servers,
)
from tools.registry import registry


def call(tool, **args):
    name = mcp_prefixed_tool_name("transitwatch", tool)
    if name not in names:
        raise SystemExit(f"Missing MCP tool: {name}")
    reply = registry.dispatch(name, args)
    envelope = json.loads(reply) if isinstance(reply, str) else reply
    if "structuredContent" not in envelope:
        raise SystemExit(f"Unexpected response from {tool}: {envelope}")
    print(f"Hermes → {name}", file=sys.stderr)
    return envelope["structuredContent"]


try:
    names = discover_mcp_tools()
    if sys.argv[1] == "ops":
        refresh = call("sync_data")
        print(f"Refresh: {refresh['status']}", *refresh["warnings"], file=sys.stderr)
        if refresh["status"] == "failed":
            raise SystemExit("Refresh failed. Use make briefing for cached results.")
        run = call("detect_anomalies")
        report = call("get_briefing", analysis_run_id=run["analysis_run_id"], limit=3)
        if report["highlights"]:
            report["past"] = call(
                "search_memory",
                incident_id=report["highlights"][0]["incident_id"],
                limit=1,
            )["matches"]
    else:
        report = call("get_briefing", limit=1)
    print(report.get("summary") or report["status"])
    for item in report.get("past", []):
        print(
            f"Closest past event: #{item['id']} {item['service']} {item['event_date']} {item['change_pct']:+.1f}% (score {item['similarity']:.2f})"
        )
finally:
    shutdown_mcp_servers()
