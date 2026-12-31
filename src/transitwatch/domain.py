"""Only canonical, typed fields cross the boundary into the database."""

import re
from collections import Counter
from datetime import date
from enum import StrEnum
from statistics import median
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from .config import Settings, today

Source = Literal["ktmb_daily", "headline"]
Severity = Literal["LOW", "MEDIUM", "HIGH"]
Kind = Literal["RIDERSHIP_DROP", "RIDERSHIP_SPIKE"]
Status = Literal["active", "resolved"]


class Service(StrEnum):
    KOMUTER = "komuter"
    UTARA = "komuter_utara"
    ETS = "ets"
    INTERCITY = "intercity"
    TEBRAU = "shuttle_tebrau"
    RKL = "bus_rkl"
    RKN = "bus_rkn"
    RPN = "bus_rpn"
    KJ = "rail_lrt_kj"
    PJY = "rail_mrt_pjy"
    MONORAIL = "rail_monorail"
    AMPANG = "rail_lrt_ampang"
    KAJANG = "rail_mrt_kajang"
    SHAH_ALAM = "rail_lrt_shah_alam"


KTMB = {
    "rail_komuter": Service.KOMUTER,
    "rail_komuter_utara": Service.UTARA,
    "rail_ets": Service.ETS,
    "rail_intercity": Service.INTERCITY,
    "rail_tebrau": Service.TEBRAU,
}
HEADLINE = {**KTMB, **{s.value: s for s in Service if s not in KTMB.values()}}


class Observation(BaseModel):
    source: Source
    service: Service
    observation_date: date
    ridership: int = Field(strict=True, ge=0, le=2**63 - 1)

    @field_validator("observation_date", mode="before")
    @classmethod
    def valid_date(cls, v):
        if isinstance(v, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v):
            v = date.fromisoformat(v)
        if type(v) is not date or v > today():
            raise ValueError("Expected a non-future calendar date")
        return v

    @field_validator("ridership", mode="before")
    @classmethod
    def trips(cls, v):
        if isinstance(v, str) and re.fullmatch(r"[0-9]{1,19}", v.strip()):
            return int(v)
        if isinstance(v, float) and v.is_integer():
            return int(v)
        return v


def clean(source: Source, rows: list) -> tuple[list[Observation], Counter]:
    stats = Counter(
        received=0,
        inserted=0,
        updated=0,
        unchanged=0,
        rejected=0,
        duplicates=0,
        conflicts=0,
    )
    valid: dict[tuple, Observation] = {}
    conflicts = set()
    for row in rows:
        items = []
        if isinstance(row, dict):
            if source == "ktmb_daily":
                service = row.get("service")
                if isinstance(service, str) and service in KTMB.values():
                    items.append((service, row.get("ridership")))
            else:
                items.extend((s, row[k]) for k, s in HEADLINE.items() if k in row)
        if not items:
            stats.update(received=1, rejected=1)
            continue
        for name, value in items:
            stats["received"] += 1
            try:
                obs = Observation.model_validate(
                    {
                        "source": source,
                        "service": name,
                        "observation_date": row.get("date"),
                        "ridership": value,
                    }
                )
            except ValidationError:
                stats["rejected"] += 1
                continue
            key = (obs.service, obs.observation_date)
            if key in conflicts:
                stats["rejected"] += 1
            elif key not in valid:
                valid[key] = obs
            elif valid[key] == obs:
                stats["duplicates"] += 1
            else:
                del valid[key]
                conflicts.add(key)
                stats.update(rejected=2, conflicts=1)
    return list(valid.values()), stats


class Incident(BaseModel):
    service: Service
    event_date: date
    event_type: Kind
    actual: int
    baseline: float
    change_pct: float
    severity: Severity | None
    status: Status
    source: Source


def deviation(
    actual: int, history: list[int], settings: Settings
) -> tuple[float, float, Severity | None] | None:
    if len(history) < 3:
        return None
    baseline = float(median(history))
    if baseline < settings.minimum:
        return None
    pct = 100 * (actual - baseline) / baseline
    low, medium, high = settings.thresholds
    size = abs(pct)
    severity: Severity | None = (
        "HIGH"
        if size >= high
        else "MEDIUM"
        if size >= medium
        else "LOW"
        if size >= low
        else None
    )
    return baseline, round(pct, 4), severity
