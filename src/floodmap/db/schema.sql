-- Times are whole seconds since 1970-01-01 UTC. Storing them as integers
-- makes "three hours earlier" simple subtraction.
-- STRICT makes SQLite reject values of the wrong type.

CREATE TABLE IF NOT EXISTS gauges (
    id        TEXT PRIMARY KEY,  -- USGS monitoring location ID
    name      TEXT NOT NULL,
    county    TEXT,
    site_type TEXT NOT NULL,
    latitude  REAL NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude REAL NOT NULL CHECK (longitude BETWEEN -180 AND 180)
) STRICT;

-- One gauge can have several sensors, each with its own time series.
CREATE TABLE IF NOT EXISTS time_series (
    id       TEXT PRIMARY KEY,
    gauge_id TEXT NOT NULL REFERENCES gauges (id)
) STRICT;

CREATE INDEX IF NOT EXISTS time_series_by_gauge ON time_series (gauge_id);

CREATE TABLE IF NOT EXISTS readings (
    id              INTEGER PRIMARY KEY,
    time_series_id  TEXT NOT NULL REFERENCES time_series (id),
    observed_at     INTEGER NOT NULL,
    level_ft        REAL,  -- NULL when USGS reports the value as missing
    approval_status TEXT NOT NULL,
    -- Prevents duplicates. SQLite also builds an index for this, which
    -- serves queries for one series over a range of times.
    UNIQUE (time_series_id, observed_at)
) STRICT;

-- For queries by time across every series, such as removing old readings.
CREATE INDEX IF NOT EXISTS readings_by_time ON readings (observed_at);

-- A run with no finished_at is still going, or was cut off.
CREATE TABLE IF NOT EXISTS ingestion_runs (
    id           INTEGER PRIMARY KEY,
    started_at   INTEGER NOT NULL,
    finished_at  INTEGER CHECK (finished_at >= started_at),
    rows_added   INTEGER NOT NULL DEFAULT 0 CHECK (rows_added >= 0),
    rows_revised INTEGER NOT NULL DEFAULT 0 CHECK (rows_revised >= 0),
    error        TEXT  -- NULL unless the run failed
) STRICT;
