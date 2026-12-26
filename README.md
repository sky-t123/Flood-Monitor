# River and Flood Monitor

A web app that collects USGS river levels across Alabama and maps how fast each one is rising or falling.

> Unofficial student project using provisional USGS data. Not for safety decisions. For flood warnings, visit [weather.gov](https://www.weather.gov).

The app loads the last 7 days of Alabama readings from USGS into SQLite and adds new ones every 15 minutes. It works out whether each gauge is rising, steady or falling, and shows them on an interactive map with filters, 7-day water level charts and a list of the fastest-rising gauges.

**Live demo:** https://alabama-river-monitor.fly.dev

![The map of Alabama gauges with a 7-day water level chart open](docs/screenshot.jpg)

**Tools:** Python, Flask, SQLite, JavaScript, Leaflet, Chart.js, Requests, Gunicorn, Docker, Fly.io, pytest, GitHub Actions

## Architecture

```mermaid
flowchart LR
    usgs[USGS Water Data API]
    subgraph app [One machine]
        collector[Collector<br>every 15 minutes]
        db[(SQLite)]
        web[Flask website<br>and JSON API]
    end
    browser[Browser<br>map and charts]
    tiles[USGS map tiles]

    usgs -->|new and revised readings| collector
    collector -->|writes| db
    db -->|reads only| web
    web -->|page and JSON| browser
    tiles --> browser
```

The collector asks USGS for changes and saves them. The website only reads the database, so a visitor never waits on USGS. Both run from the same Docker image.

## Run it with Docker

You need [Docker](https://docs.docker.com/get-started/get-docker/) with Compose.

```
git clone https://github.com/sky-t123/Flood-Monitor.git
cd Flood-Monitor
docker compose up
```

Then open http://localhost:8000. The first run loads 7 days of readings, which takes about a minute. The database is kept in a Docker volume, so it survives restarts and rebuilds.

Press Ctrl+C to stop. To also delete the stored readings, run `docker compose down --volumes`.

A USGS API key is optional and raises the rate limit. To use one, [request a key](https://api.waterdata.usgs.gov/signup) and set the `USGS_API_KEY` environment variable before starting. Never commit it.

## Set up for development

Requires Python 3.13 or newer. In the project folder:

```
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

Start collecting readings (press Ctrl+C to stop):

```
python -m floodmap.scheduler
```

The first run loads the last 7 days. Readings are saved in `data/floodmap.db`, or wherever the `FLOODMAP_DATABASE` environment variable points.

In a second terminal, start the website, then open http://127.0.0.1:5000:

```
flask --app floodmap.web.app run
```

## Deploy to Fly.io

The settings are in [`fly.toml`](fly.toml). To run your own copy, change the app name there, then create the app and deploy it:

```
fly apps create your-app-name
fly deploy --ha=false
```

`--ha=false` creates one machine instead of two, because both would need the same database. This uses paid resources, so check the [current prices](https://fly.io/docs/about/pricing/) first.

## API

| Endpoint | Returns |
|---|---|
| `GET /api/gauges?county=&status=` | Active gauges with their level, 3-hour change and status |
| `GET /api/gauges/<id>/readings?hours=168` | One gauge's readings, oldest first (1 to 168 hours) |
| `GET /api/rising?limit=10` | The fastest-rising gauges (1 to 50) |
| `GET /api/health` | Whether the data is current and when it was last updated |

A status is `rising_quickly`, `rising`, `steady`, `falling` or `no_recent_data`. Times are in UTC. Errors look like this:

```json
{"error": {"status": 400, "message": "limit must be a whole number from 1 to 50."}}
```

## Design decisions and tradeoffs

- **Code lives in `src/`.** Tests run against the installed package, which catches packaging mistakes early. The cost is one extra install step.
- **Fetching and parsing are separate.** The client handles the network and the parser handles the data, so each can be tested alone. Tests use saved USGS responses and never call the live service.
- **One bad record does not stop an update.** Malformed records are skipped and logged. If a whole response is unreadable, the update fails with a clear error.
- **Retries are limited.** Temporary failures get up to four attempts with increasing waits. If USGS asks for a wait of more than a minute, the app stops instead of holding up the job.
- **The database prevents duplicates.** A unique constraint on the time series and observation time makes imports safe to repeat, even if two overlap. If USGS revises a reading from the last 7 days, the stored value is updated.
- **Each run asks for what changed since the last successful run.** On an empty database, that means the last 7 days, so the first load and catching up after an outage use the same code.
- **Each page is saved in its own transaction.** A page is stored completely or not at all, and an interrupted load keeps the pages it finished. If USGS is unavailable, stored data stays as it was and the failure is recorded.
- **A run is only a success if nothing needs retrying.** If a new gauge's details cannot be fetched, the other gauges are still saved, but the run counts as failed so the next one asks for the skipped readings again.
- **The collector is a separate process from the website.** A slow USGS request cannot hold up a visitor. The cost is having two processes to run, which Docker Compose handles.
- **Times are stored as whole UTC seconds.** This makes "three hours earlier" simple subtraction. The cost is that raw rows are harder to read by eye.
- **SQL finds the readings and Python judges them.** One query pairs each gauge's latest reading with the one closest to 3 hours earlier. A small function then turns the change into a status, which keeps the rules easy to test.
- **A gap means no trend.** The earlier reading must be within 30 minutes of the 3-hour mark. Otherwise the gauge shows no recent data instead of a misleading change.
- **The API only reads the database.** It never calls USGS, so pages stay fast and stored data stays available when USGS is down. The cost is that data can be about 15 minutes behind.
- **Old data is reported, not treated as a crash.** The health endpoint returns 200 with `"status": "stale"`, so a hosting service does not restart a working website.
- **The browser does the filtering.** The page loads all the gauges once (about 200), so filters respond instantly. With many thousands of gauges, the server should filter instead, which the API already supports.
- **Gauge names are tidied only for display.** USGS names are mostly capitals and abbreviations, so the page makes them easier to read. The API keeps the official names.
- **Shape and color both show status.** Each status has its own shape, so the map does not depend on telling colors apart.
- **Charts show gaps as gaps.** The line breaks when readings are more than 2 hours apart, instead of suggesting levels nobody measured. The scale fits each gauge's own range, because some gauges read above 500 feet and a real rise would be invisible on a scale from zero.
- **A chart's readings load when its gauge is selected.** This keeps the map quick to open. The cost is a short wait for each chart.
- **Leaflet and Chart.js are stored in the project.** The site does not depend on a CDN. The cost is updating them by hand.
- **Map tiles come from the USGS National Map.** They are public domain, need no key, and show rivers clearly. The address is in one config file, and the gauges still work if the tiles fail.
- **The Docker image uses exact library versions.** Every build gets the versions that were tested. The cost is updating them by hand.
- **Each website process has four threads.** One slow connection does not hold up other visitors. Many at once still could, so a public copy should sit behind a proxy, as the demo does on Fly.io.
- **One image, two containers.** The website and collector run from the same image but fail and restart separately. They share a database file, so both must run on the same machine.
- **The demo runs both parts on one Fly.io machine.** A Fly.io disk attaches to only one machine, so `start-both.sh` runs them together. If either one stops, it stops the other and the machine restarts, so the site cannot look healthy while its data goes out of date. The cost is a short outage during each restart or deployment.
- **Trend settings live in one file.** See [`config.py`](src/floodmap/config.py). The thresholds are this project's own, not official flood levels.

## Known limits

- USGS marks recent readings as provisional and may revise them.
- Outages longer than 7 days leave a gap in the stored data.
- Readings are kept for 30 days, but the site shows only the last 7. The rest leaves room for longer charts later.
- Revisions to readings more than 7 days old are not picked up.
- The browser code is checked by hand, not by automated tests.
- A rise is not always caused by rain. Tides affect gauges near the coast, and dam releases affect gauges downstream.
- Water levels are measured from each gauge's own reference point, so levels at two gauges cannot be compared directly.

## License

[MIT](LICENSE). Leaflet and Chart.js keep their own licenses, stored next to their files.
