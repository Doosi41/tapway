"""Typed stdio API. No arbitrary URLs, paths or commands in tool arguments."""

import json
from datetime import date
from typing import Annotated

from mcp.server import MCPServer
from pydantic import Field

from .analysis import analyze
from .briefing import briefing
from .config import Settings
from .domain import Incident, Kind, Observation, Service, Severity, Status
from .memory import incidents, search
from .sources import Selection, metadata, sync
from .storage import database

Limit = Annotated[int, Field(ge=1, le=100)]


def create_server(settings: Settings) -> MCPServer:
    server = MCPServer("TransitWatch", log_level="WARNING")

    @server.tool()
    def sync_data(
        source: Selection = "all", days: Annotated[int, Field(ge=1, le=365)] = 90
    ) -> dict[str, object]:
        """Download public ridership and update the cache. Only run when refresh is requested."""
        with database(settings) as db:
            return sync(db, settings, source, days)

    @server.tool()
    def detect_anomalies(
        service: Service | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> dict[str, object]:
        """Recompute cached trips vs prior weekdays. Persist changes. Default is all cached dates; returns at most ten details."""
        with database(settings) as db:
            return analyze(db, settings, service, start_date, end_date)

    @server.tool()
    def list_incidents(
        service: Service | None = None,
        severity: Severity | None = None,
        status: Status | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: Limit = 20,
    ) -> dict[str, object]:
        """List saved deviations, latest dates first. Active means still statistically anomalous, not a confirmed outage."""
        with database(settings) as db:
            return {
                "incidents": incidents(
                    db, service, severity, status, start_date, end_date, limit
                )
            }

    @server.tool()
    def search_memory(
        incident_id: int | None = None,
        query: Annotated[str, Field(max_length=150)] | None = None,
        service: Service | None = None,
        event_type: Kind | None = None,
        limit: Limit = 5,
    ) -> dict[str, object]:
        """Find earlier similar events by incident_id or search English keywords, service or event_type."""
        with database(settings) as db:
            return {
                "matches": search(db, incident_id, query, service, event_type, limit)
            }

    @server.tool()
    def get_briefing(
        analysis_run_id: int | None = None, limit: Limit = 5
    ) -> dict[str, object]:
        """Read changes and recommended checks from an analysis run. Omit analysis_run_id for the latest."""
        with database(settings) as db:
            return briefing(db, analysis_run_id, limit)

    @server.resource("transitwatch://datasets", mime_type="application/json")
    def datasets() -> str:
        """Provenance, cadence, last successful import and latest available dates."""
        with database(settings) as db:
            return json.dumps(metadata(db))

    @server.resource("transitwatch://schema", mime_type="application/json")
    def schema() -> str:
        """Trip units and statistical rules for interpreting findings."""
        return json.dumps(
            {
                "observation": Observation.model_json_schema(),
                "incident": Incident.model_json_schema(),
                "units": "Trips, not unique people",
                "baseline": "Median of 3-4 preceding same weekdays within 28 days",
                "minimum_baseline": settings.minimum,
                "absolute_percent_thresholds": dict(
                    zip(("LOW", "MEDIUM", "HIGH"), settings.thresholds, strict=True)
                ),
            }
        )

    return server
