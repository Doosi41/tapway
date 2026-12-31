import asyncio
import json
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

from transitwatch.server import create_server
from transitwatch.sources import API, CATALOG
from transitwatch.storage import ingest


def test_tools_and_resources(config, daily, catalog, respx_mock):
    respx_mock.get(CATALOG).respond(200, json=catalog)
    respx_mock.get(API, params={"id": "ridership_ktmb_daily"}).respond(200, json=daily)
    respx_mock.get(API, params={"id": "ridership_headline"}).respond(
        200, json=[{"date": "2025-01-06", "rail_komuter": 25000}]
    )

    async def run():
        async with Client(create_server(config)) as client:
            assert {t.name for t in (await client.list_tools()).tools} == {
                "sync_data",
                "detect_anomalies",
                "list_incidents",
                "search_memory",
                "get_briefing",
            }
            assert {str(r.uri) for r in (await client.list_resources()).resources} == {
                "transitwatch://datasets",
                "transitwatch://schema",
            }

            async def call(name, **kwargs):
                result = await client.call_tool(name, kwargs)
                assert not result.is_error, result.content
                return result.structured_content

            assert (await call("sync_data"))["status"] == "success"
            assert (await call("detect_anomalies"))["new"] == 1
            assert (await call("list_incidents", severity="HIGH"))["incidents"][0][
                "service"
            ] == "komuter"
            assert (await call("get_briefing"))["highlights"][0]["recommended_action"]
            assert (await call("search_memory", query="drop"))["matches"][0][
                "change_pct"
            ] == -40
            schema = json.loads(
                (await client.read_resource("transitwatch://schema")).contents[0].text
            )
            assert schema["observation"]["properties"]["ridership"]["minimum"] == 0
            meta = json.loads(
                (await client.read_resource("transitwatch://datasets")).contents[0].text
            )
            assert len(meta["datasets"]) == 2 and meta["datasets"][0]["catalog_checked"]
            for tool, args in [
                ("sync_data", {"source": "untrusted"}),
                ("list_incidents", {"limit": 101}),
                ("search_memory", {}),
                ("detect_anomalies", {"service": "unknown"}),
            ]:
                assert (await client.call_tool(tool, args)).is_error

    asyncio.run(run())


def test_restart_stdio(db, daily, config):
    ingest(db, "ktmb_daily", daily)
    params = StdioServerParameters(
        command=str(Path(sys.executable).with_name("transitwatch")),
        args=["server"],
        env={"TRANSITWATCH_DB": str(config.db)},
    )

    async def run():
        for key in ["new", "unchanged"]:
            async with Client(params) as client:
                result = await client.call_tool("detect_anomalies")
                assert result.structured_content[key] == 1

    asyncio.run(run())
    assert db.execute("SELECT COUNT(*) FROM incident_history").fetchone()[0] == 1
