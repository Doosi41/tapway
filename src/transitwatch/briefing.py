import json

from .analysis import RANK
from .sources import freshness
from .storage import DB


def action(event: dict) -> str:
    if event["status"] == "resolved":
        return "Review the correction and close any outstanding data check."
    if event["event_type"] == "RIDERSHIP_DROP":
        return "Check service logs and ticketing availability for this date."
    return "Check the event calendar and review capacity for similar days."


def briefing(db: DB, analysis_run_id: int | None = None, limit: int = 5) -> dict:
    row = db.execute(
        """SELECT created,report FROM analysis_runs WHERE (? IS NULL OR id=?)
                    ORDER BY id DESC LIMIT 1""",
        (analysis_run_id, analysis_run_id),
    ).fetchone()
    if not row:
        if analysis_run_id is not None:
            raise ValueError("Unknown analysis run")
        return {"status": "Run detect_anomalies first", "freshness": freshness(db)}
    report = json.loads(row["report"])
    changes = report.pop("incidents")
    changes.sort(key=lambda x: RANK[x["severity"]], reverse=True)
    result = {
        **report,
        "analyzed_at": row["created"],
        "overall_change_severity": changes[0]["severity"] if changes else None,
        "affected_services": sorted({e["service"] for e in changes}),
        "highlights": [{**e, "recommended_action": action(e)} for e in changes[:limit]],
        "omitted": max(0, len(changes) - limit),
    }
    result["summary"] = render(result)
    return result


def render(report: dict) -> str:
    if "status" in report:
        return report["status"]
    lines = [
        f"TransitWatch | run {report['analysis_run_id']} | {report['analyzed_at']}",
        f"New {report['new']} · Changed {report['changed']} · Reopened {report['reopened']} · Resolved {report['resolved']} · Unchanged {report['unchanged']}",
        "Latest observations: "
        + ", ".join(
            f"{k} {v or 'unavailable'}"
            for k, v in report["freshness"]["latest_dates"].items()
        ),
    ]
    if report["affected_services"]:
        lines.append("Affected services: " + ", ".join(report["affected_services"]))
    elif report["unchanged"]:
        lines.append("No changes. Prior deviations remain on record.")
    elif not report["normal"]:
        lines.append("No observations with an adequate baseline in this selection.")
    if report["insufficient_data"]:
        lines.append(
            f"Skipped {report['insufficient_data']} observations with insufficient history or low baseline."
        )
    lines.extend(report["freshness"]["warnings"])
    for e in report["highlights"]:
        before = (
            f" (previously {e['previous']['change_pct']:+.1f}%)"
            if "previous" in e
            else ""
        )
        lines.append(
            f"#{e['incident_id']} {e['change_type']} {e['severity'] or 'NORMAL'} | {e['event_date']} {e['service']} | "
            f"{e['actual']:,} vs {e['baseline']:,g} trips, {e['change_pct']:+.1f}%{before}. {e['recommended_action']}"
        )
    if report["omitted"]:
        lines.append(f"{report['omitted']} further changes omitted.")
    return "\n".join(lines)
