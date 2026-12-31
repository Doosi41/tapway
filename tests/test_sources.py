import httpx
import pytest

from transitwatch.sources import API, CATALOG, download, metadata, sync


def test_partial_failure(db, daily, config, respx_mock, monkeypatch):
    monkeypatch.setattr("transitwatch.sources.time.sleep", lambda _: None)
    respx_mock.get(CATALOG).respond(200, json={})
    respx_mock.get(API, params={"id": "ridership_ktmb_daily"}).respond(200, json=daily)
    failed = respx_mock.get(API, params={"id": "ridership_headline"}).respond(503)
    result = sync(db, config)
    assert failed.call_count == 3 and result["status"] == "partial_success"
    assert result["warnings"] and result["sources"][1]["status"] == "failed"
    assert metadata(db)["datasets"][0]["latest_date"] == "2025-02-03"


def test_retries(respx_mock, monkeypatch):
    delays = []
    monkeypatch.setattr("transitwatch.sources.time.sleep", delays.append)
    respx_mock.get(API).mock(
        side_effect=[
            httpx.ReadTimeout("temp"),
            httpx.Response(429, headers={"Retry-After": "2"}),
            httpx.Response(200, json=[]),
        ]
    )
    with httpx.Client() as client:
        assert download(client, API) == []
    assert delays == [0.5, 2]


def test_bound_response(respx_mock, monkeypatch):
    monkeypatch.setattr("transitwatch.sources.MAX_BYTES", 3)
    respx_mock.get(API).respond(200, content=b"1234")
    with httpx.Client() as client, pytest.raises(ValueError):
        download(client, API)


def test_invalid_payload(db, config, respx_mock, catalog):
    respx_mock.get(CATALOG).respond(200, json=catalog)
    respx_mock.get(API).respond(200, json={})
    assert sync(db, config)["status"] == "failed"
    assert metadata(db)["datasets"][0]["catalog_checked"]
    with pytest.raises(ValueError):
        sync(db, config, days=366)
