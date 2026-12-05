# GB Wind Day-Ahead Forecast Evaluation

A reproducible evaluation of Great Britain wind-generation forecasts, with strict
delivery-day cutoffs, archived numerical weather forecasts, rolling-origin model
comparisons, and quantile uncertainty metrics. This is an offline research and
portfolio project; it is not a dispatch, procurement, or cash-out decision tool.

## What it does

- Aligns Elexon FUELHH actuals (half-hourly) with hourly WINDFOR forecasts and
  reports hourly results only when the two actual half-hours are both present.
- For delivery day **D**, selects only Elexon forecast publications at or before
  **D-1 11:00 UTC**.
- Uses archived ECMWF IFS single-run weather forecasts, not reanalysis, to train
  weather-only and weather-plus-WINDFOR LightGBM models.
- Evaluates the models with expanding-window rolling-origin splits by delivery
  day, fixed seeds, day-cluster bootstrap confidence intervals, and skill scores
  against both raw WINDFOR and a training-fold linear recalibration.
- Compares raw WINDFOR with a trailing seven-day bias correction using only
  delivery days D-8 through D-2.
- Fits LightGBM P10/P50/P90 forecasts and reports pinball loss and P10–P90
  interval coverage. Measured under-coverage is shown rather than calibrated
  away.

## Data and cutoff caveat

The committed dataset covers **2025-01-01 through 2025-12-31**:

- 17,520 FUELHH half-hour actual records.
- 8,760 hourly-aligned observations with actuals and eligible Elexon forecasts.
- 365 archived ECMWF IFS daily runs, or 43,800 hourly values across five fixed,
  unweighted regional sample points.

The Elexon archive and weather archive include checksum manifests. Open-Meteo's
Single Runs API provides the ECMWF run initialization time, but not historical
per-run publication timestamps. The project therefore checks the documented
conservative estimate `run initialization + 6 hours` (D-1 06:00 UTC) against
the D-1 11:00 UTC cutoff. This leaves five hours of estimated margin, but is not
proof of the exact publication time for every historical run. See the [full
evaluation report](docs/report.md) and the [NWP manifest](backend/data/validated_nwp_2025/manifest_nwp_2025-01-01_2025-12-31.json).

## Does weather add value over the official forecast?

Measured on the 2025 archive with 60 initial training days, the weather-plus-
WINDFOR LightGBM achieved **994.27 MW MAE** (95% day-bootstrap CI:
936.30–1,054.06 MW) over 7,320 out-of-fold hours from 2025-03-02 through
2025-12-31. Its MAE skill was **39.6% vs. raw WINDFOR** and **13.1% vs.
WINDFOR linearly recalibrated within each training fold**. The second
comparison is the added-value test beyond a simple correction of the official
forecast.

The weather-only LightGBM MAE was 1,295.77 MW; the recalibrated WINDFOR MAE
was 1,143.83 MW. Weather-only features alone therefore did not beat the
recalibrated official forecast on this test period. The nominal 80% P10–P90
weather-only interval covered 60.2% of out-of-fold hours (95% day-bootstrap
CI 57.7%–62.7%), indicating under-coverage. See [the full evaluation
report](docs/report.md) for all baselines, intervals, and caveats.

## Run locally (Windows PowerShell)

The backend reads configuration from environment variables; it does not
automatically load `backend/.env.example`.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

$env:RAW_DATA_DIR = "data/raw"
$env:WINDFOR_DATA_DIR = "data/validated_windfor_2025"
$env:NWP_DATA_DIR = "data/validated_nwp_2025"
$env:DATABASE_PATH = "data/processed/energy_analytics_2025.db"
$env:ANALYSIS_YEAR = "2025"
$env:ANALYSIS_MONTH = "1"
$env:ANALYSIS_START = "2025-01-01"
$env:ANALYSIS_END = "2025-12-31"
$env:CUTOFF_HOUR_UTC = "11"

python -m app.services.ingestion
python -m uvicorn app.main:app --reload
```

In another terminal:

```powershell
cd frontend
npm ci
$env:VITE_API_BASE_URL = "http://localhost:8000"
npm run dev
```

Open the Vite URL printed in the terminal. The **Model evaluation** link jumps
to the Evaluation panel. The rolling-origin benchmark is run when requested,
not on initial dashboard load. Its API endpoint is
`GET /api/evaluation/benchmark`.

To run the tests and production frontend build:

```powershell
cd backend
python -m pytest -q

cd ..\frontend
npm ci
npm run build
```

## Run with Docker Compose

The Compose, Render, and backend Docker configurations select the committed
2025 data directories and cutoff settings. With Docker Compose installed:

```powershell
docker compose up --build
```

The frontend is served at `http://localhost:3000`; the backend API is at
`http://localhost:8000`.

## Repository map

- [`backend/app/services/alignment.py`](backend/app/services/alignment.py) —
  hourly alignment and Elexon cutoff selection.
- [`backend/app/services/evaluation.py`](backend/app/services/evaluation.py) —
  feature validation, rolling-origin fits, point/quantile metrics and bootstrap
  intervals.
- [`backend/data/raw/manifest_2025-01-01_2025-12-31.json`](backend/data/raw/manifest_2025-01-01_2025-12-31.json) —
  FUELHH archive provenance and checksums.
- [`backend/data/validated_windfor_2025/manifest_windfor_2024-12-31_2025-12-31.json`](backend/data/validated_windfor_2025/manifest_windfor_2024-12-31_2025-12-31.json) —
  WINDFOR archive provenance and checksums.
- [`backend/data/validated_nwp_2025/manifest_nwp_2025-01-01_2025-12-31.json`](backend/data/validated_nwp_2025/manifest_nwp_2025-01-01_2025-12-31.json) —
  NWP source, sampling, run times, availability assumption and checksums.
- [`docs/report.md`](docs/report.md) — methods, results, limitations, and
  reproducibility notes.
