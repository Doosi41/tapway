"""Recompute in date order. One transaction covers a run, its history and FTS."""

import json
from collections import Counter
from datetime import date, timedelta

from .config import Settings, now
from .domain import Incident, Service, deviation
from .sources import freshness
from .storage import DB

RANK = {None: 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3}


def save_event(db: DB, event: Incident, run: int) -> dict | None:
    state = event.model_dump(mode="json")
    previous = db.execute(
        "SELECT * FROM incidents WHERE service=? AND event_date=?",
        (event.service, event.event_date.isoformat()),
    ).fetchone()
    if previous is None:
        if event.status == "resolved":
            return None
        change = "NEW"
    elif event.status == "resolved":
        if previous["status"] == "resolved":
            return None
        change = "RESOLVED"
        # Preserve the original direction when a correction brings trips back to normal.
        state["event_type"] = previous["event_type"]
    elif previous["status"] == "resolved":
        change = "REOPENED"
    elif all(previous[k] == v for k, v in state.items() if k != "source"):
        if previous["source"] != event.source:
            db.execute(
                "UPDATE incidents SET source=? WHERE id=?",
                (event.source, previous["id"]),
            )
        return {"change_type": "UNCHANGED"}
    else:
        change = "CHANGED"
    row = db.execute(
        """INSERT INTO incidents(service,event_date,event_type,actual,baseline,change_pct,severity,status,source,updated,version)
      VALUES(:service,:event_date,:event_type,:actual,:baseline,:change_pct,:severity,:status,:source,:updated,1)
      ON CONFLICT(service,event_date) DO UPDATE SET
        event_type=:event_type,actual=:actual,baseline=:baseline,change_pct=:change_pct,
        severity=:severity,status=:status,source=:source,updated=:updated,version=version+1
      RETURNING id,version""",
        {**state, "updated": now()},
    ).fetchone()
    incident_id = row["id"]
    db.execute(
        "INSERT INTO incident_history VALUES(?,?,?,?,?)",
        (incident_id, row["version"], run, change, json.dumps(state)),
    )
    description = " ".join(
        [
            event.service,
            state["event_type"].replace("_", " "),
            event.severity or "normal",
            event.status,
        ]
    )
    db.execute(
        "INSERT OR REPLACE INTO memory_fts(rowid,description) VALUES(?,?)",
        (incident_id, description),
    )
    result = {**state, "incident_id": incident_id, "change_type": change}
    if previous:
        result["previous"] = {
            k: previous[k]
            for k in ("actual", "baseline", "change_pct", "severity", "status")
        }
    return result


def analyze(
    db: DB,
    settings: Settings,
    service: Service | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict:
    if start_date and end_date and start_date > end_date:
        raise ValueError("Invalid date range")
    with db:
        db.execute("BEGIN IMMEDIATE")
        run = db.execute(
            "INSERT INTO analysis_runs VALUES(NULL,?,'{}') RETURNING id", (now(),)
        ).fetchone()[0]
        # Audited headline wins for the same date and service. Keep both originals.
        data: dict[tuple, tuple] = {}
        discrepancies = 0
        for row in db.execute(
            """SELECT service,day,trips,source FROM observations
                    WHERE (? IS NULL OR service=?) ORDER BY day,service,(source='headline') ASC""",
            (service, service),
        ):
            key = (row["service"], date.fromisoformat(row["day"]))
            if key in data and data[key][0] != row["trips"]:
                discrepancies += 1
            data[key] = (row["trips"], row["source"])
        counts = Counter(
            new=0,
            changed=0,
            resolved=0,
            reopened=0,
            unchanged=0,
            insufficient_data=0,
            normal=0,
        )
        changes = []
        for (name, day), (actual, source) in data.items():
            if (start_date and day < start_date) or (end_date and day > end_date):
                continue
            history = [
                data[name, d][0]
                for i in range(1, 5)
                if (name, d := day - timedelta(weeks=i)) in data
            ]
            result = deviation(actual, history, settings)
            if not result:
                counts["insufficient_data"] += 1
                continue
            baseline, pct, severity = result
            event = Incident(
                service=name,
                event_date=day,
                actual=actual,
                baseline=baseline,
                change_pct=pct,
                event_type="RIDERSHIP_DROP" if actual < baseline else "RIDERSHIP_SPIKE",
                severity=severity,
                status="active" if severity else "resolved",
                source=source,
            )
            change = save_event(db, event, run)
            if not change:
                counts["normal"] += 1
                continue
            counts[change["change_type"].lower()] += 1
            if change["change_type"] != "UNCHANGED":
                changes.append(change)
        changes.sort(
            key=lambda x: (x["event_date"], RANK[x["severity"]], abs(x["change_pct"])),
            reverse=True,
        )
        report = {
            "analysis_run_id": run,
            "service": service,
            "start_date": str(start_date) if start_date else None,
            "end_date": str(end_date) if end_date else None,
            **counts,
            "source_discrepancies": discrepancies,
            "freshness": freshness(db),
            "incidents": changes,
        }
        db.execute(
            "UPDATE analysis_runs SET report=? WHERE id=?", (json.dumps(report), run)
        )
    return {**report, "incidents": changes[:10]}
