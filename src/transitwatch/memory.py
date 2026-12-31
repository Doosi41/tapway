import re
from datetime import date

from .domain import Kind, Service, Severity, Status
from .storage import DB


def incidents(
    db: DB,
    service: Service | None = None,
    severity: Severity | None = None,
    status: Status | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 20,
) -> list[dict]:
    if start_date and end_date and start_date > end_date:
        raise ValueError("Invalid date range")
    rows = db.execute(
        """SELECT * FROM incidents WHERE
         (? IS NULL OR service=?) AND (? IS NULL OR severity=?) AND (? IS NULL OR status=?)
         AND event_date BETWEEN ? AND ? ORDER BY event_date DESC,abs(change_pct) DESC LIMIT ?""",
        (
            service,
            service,
            severity,
            severity,
            status,
            status,
            (start_date or date.min).isoformat(),
            (end_date or date.max).isoformat(),
            limit,
        ),
    )
    return [dict(r) for r in rows]


def similarity(a: dict, b: dict) -> float:
    same_day = (
        date.fromisoformat(a["event_date"]).weekday()
        == date.fromisoformat(b["event_date"]).weekday()
    )
    distance = abs(a["change_pct"] - b["change_pct"])
    score = (
        0.4 * (a["service"] == b["service"])
        + 0.3 * (a["event_type"] == b["event_type"])
        + 0.2 * max(0, 1 - distance / 100)
        + 0.1 * same_day
    )
    return round(score, 4)


def search(
    db: DB,
    incident_id: int | None = None,
    query: str | None = None,
    service: Service | None = None,
    event_type: Kind | None = None,
    limit: int = 5,
) -> list[dict]:
    if incident_id is None and not any([query, service, event_type]):
        raise ValueError("Provide a reference event, query, service or event type")
    ref = None
    if incident_id is not None:
        row = db.execute(
            "SELECT * FROM incidents WHERE id=?", (incident_id,)
        ).fetchone()
        if not row:
            raise ValueError("Unknown incident")
        ref = dict(row)
    filters = " WHERE (? IS NULL OR service=?) AND (? IS NULL OR event_type=?)"
    params: list = [service, service, event_type, event_type]
    sql = "SELECT i.* FROM incidents i"
    if query:
        words = re.findall(r"[A-Za-z0-9]+", query)
        if not words:
            return []
        sql += " JOIN memory_fts ON i.id=memory_fts.rowid"
        filters += " AND memory_fts MATCH ?"
        params.append(" AND ".join(f'"{w}"' for w in words))
    if ref:
        filters += " AND event_date < ?"
        params.append(ref["event_date"])
    order = " ORDER BY rank,event_date DESC" if query else " ORDER BY event_date DESC"
    matches = [dict(r) for r in db.execute(sql + filters + order, params)]
    if ref:
        for match in matches:
            match["similarity"] = similarity(ref, match)
        matches.sort(key=lambda m: m["similarity"], reverse=True)
    return matches[:limit]
