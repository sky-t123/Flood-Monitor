# River and Flood Monitor

A web app that will collect USGS river levels across Alabama and map how fast each one is rising or falling.

> Unofficial student project using provisional USGS data. Not for safety decisions. For flood warnings, visit [weather.gov](https://www.weather.gov).

**Status:** in development. The app can fetch Alabama's latest readings from USGS and store them in SQLite. The 7-day backfill, scheduled updates, the API and the map are not built yet.

**Live demo:** not deployed yet

**Screenshot:** coming with the map

**Tools used so far:** Python, SQLite, Requests, pytest, GitHub Actions

## Architecture

To be added as the parts are built.

## Setup

Requires Python 3.13 or newer.

```
git clone https://github.com/sky-t123/Flood-Monitor.git
cd Flood-Monitor
python -m venv .venv
```

Activate the virtual environment:

- Windows PowerShell: `.venv\Scripts\Activate.ps1`
- macOS or Linux: `source .venv/bin/activate`

Install the project and run the tests:

```
python -m pip install -e ".[dev]"
python -m pytest
```

A USGS API key is optional and raises the rate limit. To use one, [request a key](https://api.waterdata.usgs.gov/signup) and set the `USGS_API_KEY` environment variable. Never commit it.

## Design decisions and tradeoffs

- **Code lives in `src/`.** Tests run against the installed package, which catches packaging mistakes early. The cost is one extra install step.
- **Fetching and parsing are separate.** The client handles the network and the parser handles the data, so each can be tested alone. Tests use saved USGS responses and never call the live service.
- **One bad record does not stop an update.** Malformed records are skipped and logged. If a whole response is unreadable, the update fails with a clear error.
- **Retries are limited.** Temporary failures get up to four attempts with increasing waits. If USGS asks for a wait of more than a minute, the app stops instead of holding up the job.
- **The database prevents duplicates.** A unique constraint on the time series and observation time makes imports safe to repeat, even if two overlap. If USGS revises a reading, the stored value is updated.
- **Each import is all or nothing.** Data is fetched before anything is written, then saved in one transaction. If USGS is unavailable, the stored data stays as it was and the failure is recorded.
- **Times are stored as whole UTC seconds.** This makes "three hours earlier" simple subtraction. The cost is that raw rows are harder to read by eye.
- **Trend settings live in one file.** See [`config.py`](src/floodmap/config.py). The thresholds are this project's own, not official flood levels.

## Known limits

- USGS marks recent readings as provisional and may revise them.
- Water levels are measured from each gauge's own reference point, so levels at two gauges cannot be compared directly.

## Next steps

Load the last 7 days of readings, then collect new ones on a schedule.
