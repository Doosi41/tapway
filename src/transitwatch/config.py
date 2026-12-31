import os
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, model_validator


class Settings(BaseModel):
    db: Path = Field(
        default_factory=lambda: Path(
            os.getenv("TRANSITWATCH_DB", "data/transitwatch.db")
        )
    )
    timeout: float = Field(
        default_factory=lambda: float(os.getenv("TRANSITWATCH_TIMEOUT", "15")),
        gt=0,
        le=60,
    )
    minimum: int = Field(
        default_factory=lambda: int(os.getenv("TRANSITWATCH_MIN_BASELINE", "100")), gt=0
    )
    thresholds: tuple[int, int, int] = (15, 25, 40)

    @model_validator(mode="after")
    def ordered(self):
        low, medium, high = self.thresholds
        if not 0 < low < medium < high:
            raise ValueError("Expected 0 < low < medium < high")
        return self


def today() -> date:
    return datetime.now(ZoneInfo("Asia/Kuala_Lumpur")).date()


def now() -> str:
    return datetime.now(UTC).isoformat()
