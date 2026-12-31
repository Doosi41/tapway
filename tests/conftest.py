import pytest

from transitwatch.config import Settings
from transitwatch.sources import DATASETS
from transitwatch.storage import database


@pytest.fixture
def config(tmp_path):
    return Settings(db=tmp_path / "test.db")


@pytest.fixture
def db(config):
    with database(config) as conn:
        yield conn


@pytest.fixture
def daily():
    return [
        {"service": "komuter", "date": day, "ridership": value}
        for day, value in [
            ("2025-01-06", 25000),
            ("2025-01-13", 25000),
            ("2025-01-20", 25000),
            ("2025-01-27", 25000),
            ("2025-02-03", 15000),
        ]
    ]


@pytest.fixture
def catalog():
    return {
        "apis": [
            {
                "id": x["id"],
                "sourceUrl": "https://data.gov.my/data-catalogue/" + x["id"],
                "pricing": "free",
                "auth": "none",
            }
            for x in DATASETS.values()
        ]
    }
