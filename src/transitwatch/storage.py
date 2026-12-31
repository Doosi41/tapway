import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .config import Settings, now
from .domain import Source, clean

DB = sqlite3.Connection


@contextmanager
def database(config: Settings) -> Iterator[DB]:
    config.db.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(config.db, timeout=10)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(Path(__file__).with_name("schema.sql").read_text())
        yield db
    finally:
        db.close()


def record_run(db: DB, source: str, started: str, result: dict):
    db.execute(
        "INSERT INTO ingestion_runs(source,started,finished,status,stats) VALUES (?,?,?,?,?)",
        (source, started, now(), result["status"], json.dumps(result)),
    )
    return result


def ingest(db: DB, source: Source, rows: list, started: str | None = None) -> dict:
    started = started or now()
    records, stats = clean(source, rows)
    with db:
        db.execute("BEGIN IMMEDIATE")
        for obs in records:
            key = (source, obs.service, obs.observation_date.isoformat())
            prev = db.execute(
                "SELECT trips FROM observations WHERE source=? AND service=? AND day=?",
                key,
            ).fetchone()
            if prev and prev["trips"] == obs.ridership:
                stats["unchanged"] += 1
                continue
            db.execute(
                """INSERT INTO observations VALUES(?,?,?,?,?)
                          ON CONFLICT(source,service,day) DO UPDATE
                          SET trips=excluded.trips,updated=excluded.updated""",
                (*key, obs.ridership, now()),
            )
            stats["updated" if prev else "inserted"] += 1
        if records:
            db.execute(
                """INSERT INTO dataset_metadata(source,last_success,latest_date)
                VALUES(?,?,(SELECT MAX(day) FROM observations WHERE source=?))
                ON CONFLICT(source) DO UPDATE SET last_success=excluded.last_success,latest_date=excluded.latest_date""",
                (source, now(), source),
            )
        result = {
            "source": source,
            "status": "success" if records else "failed",
            **stats,
        }
        if not records:
            result["error"] = "No usable observations"
        return record_run(db, source, started, result)
