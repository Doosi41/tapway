import sys

from transitwatch.cli import main
from transitwatch.sources import API, CATALOG


def test_live_workflow(tmp_path, monkeypatch, capsys, daily, respx_mock, catalog):
    monkeypatch.setenv("TRANSITWATCH_DB", str(tmp_path / "cli.db"))
    respx_mock.get(CATALOG).respond(200, json=catalog)
    respx_mock.get(API, params={"id": "ridership_ktmb_daily"}).respond(200, json=daily)
    respx_mock.get(API, params={"id": "ridership_headline"}).respond(
        200, json=[{"date": "2025-01-06", "rail_komuter": 25000}]
    )

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["transitwatch", *args])
        main()
        return capsys.readouterr().out

    assert "success" in run("sync")
    first = run("analyze", "--service", "komuter")
    assert "NEW HIGH" in first and "-40.0%" in first
    assert first == run("briefing")
    assert "No changes." in run("analyze")
