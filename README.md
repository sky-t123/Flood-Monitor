# River and Flood Monitor

A web app that will collect USGS river levels across Alabama and map how fast each one is rising or falling.

> Unofficial student project using provisional USGS data. Not for safety decisions. For flood warnings, visit [weather.gov](https://www.weather.gov).

**Status:** in development. The project setup and automated tests are in place. Data collection, the API and the map are not built yet.

**Live demo:** not deployed yet

**Screenshot:** coming with the map

**Tools used so far:** Python, pytest, GitHub Actions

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

## Design decisions and tradeoffs

- **Code lives in `src/`.** Tests run against the installed package, which catches packaging mistakes early. The cost is one extra install step.
- **Trend settings live in one file.** See [`config.py`](src/floodmap/config.py). The thresholds are this project's own, not official flood levels.

## Known limits

- USGS marks recent readings as provisional and may revise them.
- Water levels are measured from each gauge's own reference point, so levels at two gauges cannot be compared directly.

## Next steps

Fetch and parse the latest Alabama readings from the USGS Water Data API.
