CREATE TABLE IF NOT EXISTS dataset_metadata (
    source TEXT PRIMARY KEY, catalog_checked TEXT, last_success TEXT, latest_date TEXT
);
CREATE TABLE IF NOT EXISTS ingestion_runs (
    id INTEGER PRIMARY KEY, source TEXT NOT NULL, started TEXT NOT NULL, finished TEXT NOT NULL,
    status TEXT NOT NULL, stats TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
    source TEXT NOT NULL, service TEXT NOT NULL, day TEXT NOT NULL,
    trips INTEGER NOT NULL CHECK(trips >= 0), updated TEXT NOT NULL,
    PRIMARY KEY(source,service,day)
);
CREATE TABLE IF NOT EXISTS analysis_runs (
    id INTEGER PRIMARY KEY, created TEXT NOT NULL, report TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY, service TEXT NOT NULL, event_date TEXT NOT NULL,
    event_type TEXT NOT NULL, severity TEXT, status TEXT NOT NULL,
    actual INTEGER NOT NULL, baseline REAL NOT NULL, change_pct REAL NOT NULL,
    source TEXT NOT NULL, version INTEGER NOT NULL, updated TEXT NOT NULL,
    UNIQUE(service,event_date)
);
CREATE TABLE IF NOT EXISTS incident_history (
    incident_id INTEGER NOT NULL REFERENCES incidents(id),
    version INTEGER NOT NULL, run_id INTEGER NOT NULL REFERENCES analysis_runs(id),
    change_type TEXT NOT NULL, snapshot TEXT NOT NULL,
    PRIMARY KEY(incident_id,version)
);
CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(description, tokenize='porter unicode61');
