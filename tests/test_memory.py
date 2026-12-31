from datetime import date

import pytest

from transitwatch.analysis import analyze
from transitwatch.briefing import briefing, render
from transitwatch.memory import incidents, search
from transitwatch.storage import database, ingest


def test_idempotent_restart(config, daily):
    with database(config) as db:
        assert ingest(db, "ktmb_daily", daily)["inserted"] == 5
        assert analyze(db, config)["new"] == 1
    with database(config) as db:
        assert ingest(db, "ktmb_daily", daily)["unchanged"] == 5
        assert analyze(db, config)["unchanged"] == 1
        assert db.execute("SELECT COUNT(*) FROM incident_history").fetchone()[0] == 1
        for i, (value, key) in enumerate(
            [(18000, "changed"), (25000, "resolved"), (35000, "reopened")], 2
        ):
            assert (
                ingest(db, "ktmb_daily", [dict(daily[-1], ridership=value)])["updated"]
                == 1
            )
            assert analyze(db, config)[key] == 1
            assert incidents(db)[0]["version"] == i
            assert len(incidents(db)) == 1
        assert db.execute("SELECT count(*) FROM memory_fts").fetchone()[0] == 1
        assert not search(db, query="drop")
        assert search(db, query="komuter spike")[0]["id"] == 1
        assert "previously -40.0%" in render(briefing(db, 3))
        assert briefing(db, 4)["highlights"][0]["status"] == "resolved"
        assert briefing(db, 5)["reopened"] == 1
        assert briefing(db, 1)["highlights"][0]["actual"] == 15000


def test_audited_priority(db, config, daily):
    ingest(db, "ktmb_daily", daily)
    analyze(db, config)
    ingest(db, "headline", [{"date": "2025-02-03", "rail_komuter": 18000.0}])
    result = analyze(db, config)
    assert result["changed"] == 1 and result["source_discrepancies"] == 1
    assert incidents(db)[0]["actual"] == 18000
    assert db.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 6


def test_similar_earlier(db, config, daily):
    ingest(
        db,
        "ktmb_daily",
        daily
        + [dict(daily[-1], date="2025-02-10", ridership=16000)]
        + [dict(r, service="ets") for r in daily],
    )
    analyze(db, config)
    ref = incidents(db, status="active", start_date=date(2025, 2, 10))[0]
    matches = search(db, incident_id=ref["id"])
    assert len(matches) == 2 and matches[0]["service"] == "komuter"
    assert matches[0]["similarity"] == pytest.approx(0.992)
    assert search(db, incident_id=matches[0]["id"]) == []
    assert not search(db, query="!!!")
    with pytest.raises(ValueError):
        search(db, incident_id=999)


def test_recalculate_baseline(db, config, daily):
    daily[0]["ridership"] = 22000
    ingest(db, "ktmb_daily", daily)
    analyze(db, config)
    ingest(db, "ktmb_daily", [dict(daily[1], ridership=22000)])
    assert analyze(db, config, start_date=date(2025, 2, 3))["changed"] == 1
    assert incidents(db)[0]["baseline"] == 23500


def test_missing_does_not_resolve(db, config, daily):
    assert "detect_anomalies" in render(briefing(db))
    ingest(db, "ktmb_daily", daily)
    analyze(db, config)
    ingest(db, "ktmb_daily", [dict(daily[-1], ridership=None)])
    result = analyze(db, config)
    assert result["unchanged"] == 1 and result["resolved"] == 0
    assert "Last sync failed" in render(briefing(db))
