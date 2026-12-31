"""Network boundary. Never follow URLs or forward free text from the catalogue."""

import json
import time
from datetime import date
from typing import Literal

import httpx

from .config import Settings, now, today
from .domain import Source
from .storage import DB, ingest, record_run

CATALOG = "https://pasarapi.xyz/api/catalogue"
API = "https://api.data.gov.my/data-catalogue/"
DATASETS: dict[Source, dict] = {
    "ktmb_daily": {
        "id": "ridership_ktmb_daily",
        "provider": "KTMB, MOT",
        "publication": "daily",
        "title": "Daily KTMB Ridership",
    },
    "headline": {
        "id": "ridership_headline",
        "provider": "Prasarana, MOT",
        "publication": "monthly",
        "title": "Daily Public Transport Ridership",
    },
}
Selection = Literal["all", "ktmb_daily", "headline"]
MAX_BYTES = 10_000_000


def metadata(db: DB) -> dict:
    result = []
    for key, info in DATASETS.items():
        row = db.execute(
            "SELECT * FROM dataset_metadata WHERE source=?", (key,)
        ).fetchone()
        result.append(
            {
                **info,
                "source": key,
                "url": "https://data.gov.my/data-catalogue/" + info["id"],
                "license": "CC BY 4.0",
                "granularity": "daily",
                "catalog_checked": None,
                "last_success": None,
                "latest_date": None,
                **(dict(row) if row else {}),
            }
        )
    return {"catalog": CATALOG, "datasets": result}


def download(client: httpx.Client, url: str, **params) -> object:
    for attempt in range(3):
        delay: float = 0.5 * 2**attempt
        try:
            with client.stream("GET", url, params=params) as response:
                if response.status_code == 429 or response.status_code >= 500:
                    retry = response.headers.get("Retry-After")
                    if retry:
                        if not retry.isdecimal() or int(retry) > 10:
                            response.raise_for_status()
                        delay = float(retry)
                    if attempt == 2:
                        response.raise_for_status()
                else:
                    response.raise_for_status()
                    buf = bytearray()
                    for chunk in response.iter_bytes(chunk_size=65536):
                        buf.extend(chunk)
                        if len(buf) > MAX_BYTES:
                            raise ValueError("Response too large")
                    return json.loads(buf)
        except httpx.TransportError:
            if attempt == 2:
                raise
        time.sleep(delay)
    raise RuntimeError("unreachable")


def check_catalog(db: DB, client: httpx.Client) -> list[str]:
    payload = download(client, CATALOG)
    if not isinstance(payload, dict) or not isinstance(payload.get("apis"), list):
        raise ValueError("Invalid catalog")
    warnings = []
    with db:
        for key, info in DATASETS.items():
            expected = {
                "id": info["id"],
                "auth": "none",
                "pricing": "free",
                "sourceUrl": "https://data.gov.my/data-catalogue/" + info["id"],
            }
            if any(
                isinstance(x, dict) and expected.items() <= x.items()
                for x in payload["apis"]
            ):
                db.execute(
                    """INSERT INTO dataset_metadata(source,catalog_checked) VALUES(?,?)
                    ON CONFLICT(source) DO UPDATE SET catalog_checked=excluded.catalog_checked""",
                    (key, now()),
                )
            else:
                warnings.append(f"Unverified catalog entry: {key}")
    return warnings


def sync(db: DB, settings: Settings, source: Selection = "all", days: int = 90) -> dict:
    if not 1 <= days <= 365 or (source != "all" and source not in DATASETS):
        raise ValueError("Invalid sync parameters")
    results = []
    with httpx.Client(timeout=settings.timeout, follow_redirects=False) as client:
        try:
            warnings = check_catalog(db, client)
        except (httpx.HTTPError, ValueError):
            warnings = ["Catalog unavailable. Using fixed data.gov.my endpoints."]
        for key, info in DATASETS.items():
            if source not in ("all", key):
                continue
            started = now()
            try:
                payload = download(
                    client,
                    API,
                    id=info["id"],
                    limit=days * (5 if key == "ktmb_daily" else 1),
                    sort="-date",
                )
                if not isinstance(payload, list):
                    raise ValueError("Invalid payload")
                results.append(ingest(db, key, payload, started))
            except (httpx.HTTPError, ValueError) as exc:
                with db:
                    results.append(
                        record_run(
                            db,
                            key,
                            started,
                            {
                                "source": key,
                                "status": "failed",
                                "error": type(exc).__name__,
                            },
                        )
                    )
    success = sum(r["status"] == "success" for r in results)
    return {
        "status": "failed"
        if not success
        else "success"
        if success == len(results) and not warnings
        else "partial_success",
        "sources": results,
        "warnings": warnings,
        "freshness": freshness(db),
    }


def freshness(db: DB) -> dict:
    dates = {}
    warnings = []
    for record in metadata(db)["datasets"]:
        source = record["source"]
        latest = record["latest_date"]
        dates[source] = latest
        if not latest:
            warnings.append(f"No data for {source}")
        elif (today() - date.fromisoformat(latest)).days > (
            3 if source == "ktmb_daily" else 45
        ):
            warnings.append(f"Stale data for {source}")
        last = db.execute(
            "SELECT status FROM ingestion_runs WHERE source=? ORDER BY id DESC LIMIT 1",
            (source,),
        ).fetchone()
        if last and last[0] == "failed":
            warnings.append(f"Last sync failed for {source}; check cached dates")
    return {"latest_dates": dates, "warnings": warnings}
