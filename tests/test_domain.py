import pytest

from transitwatch.config import Settings
from transitwatch.domain import clean, deviation


@pytest.mark.parametrize(
    "bad", [True, False, None, {}, [], 1.2, -1, "-10", " ", "x", float("inf"), 2**63]
)
def test_invalid(bad, daily):
    rows, stats = clean("ktmb_daily", [dict(daily[0], ridership=bad)])
    assert not rows and stats["rejected"] == 1


def test_dates_and_missing(daily):
    values = [
        None,
        {},
        False,
        *[
            dict(daily[0], date=d)
            for d in ["2025-02-30", "9999-12-31", "20250504", 0, None]
        ],
    ]
    rows, stats = clean("ktmb_daily", values)
    assert not rows and stats["rejected"] == len(values)


def test_wide():
    obs, stats = clean(
        "headline",
        [
            {
                "date": "2024-01-01",
                "rail_komuter": " 45 ",
                "rail_tebrau": 2.0,
                "bus_rkl": 0,
                "rail_ets": None,
            }
        ],
    )
    assert {o.service: o.ridership for o in obs} == {
        "komuter": 45,
        "shuttle_tebrau": 2,
        "bus_rkl": 0,
    }
    assert stats["rejected"] == 1


def test_conflicts(daily):
    one = daily[0]
    rows, stats = clean("ktmb_daily", [one, one, dict(one, ridership=3), one])
    assert (
        not rows
        and stats["duplicates"] == 1
        and stats["conflicts"] == 1
        and stats["rejected"] == 3
    )


@pytest.mark.parametrize(
    "actual,severity",
    [
        (55, "HIGH"),
        (60, "HIGH"),
        (75, "MEDIUM"),
        (85, "LOW"),
        (110, None),
        (130, "MEDIUM"),
        (140, "HIGH"),
    ],
)
def test_deviation(config, actual, severity):
    assert deviation(actual, [100, 100, 10000, 90], config) == (
        100.0,
        actual - 100,
        severity,
    )


def test_no_signal(config):
    for samples in ([120, 130], [0] * 3, [30] * 4):
        assert deviation(0, samples, config) is None
    with pytest.raises(ValueError):
        Settings(thresholds=(1, 5, 3))
