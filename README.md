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
  a linear sanity-check model and LightGBM.
- Evaluates the models with expanding-window rolling-origin splits by delivery
  day, fixed seeds, day-cluster bootstrap confidence intervals, and skill scores
  against the Elexon forecast.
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

## Measured benchmark

On the 2025 archive, 60 days are reserved as initial training history; the
reported out-of-fold interval is 2025-03-02 through 2025-12-31 (22 folds,
7,320 hours). MAE is 1,645.5 MW for Elexon WINDFOR, 1,437.8 MW for linear
regression, and 1,284.4 MW for LightGBM. LightGBM's observed MAE skill score
against WINDFOR is 21.9%.

The nominal 80% P10–P90 LightGBM interval covered **60.5%** of out-of-fold
hours (95% day-bootstrap CI 57.9%–63.0%), so these intervals are
under-calibrated. Additional metrics, confidence intervals, definitions, and
limitations are in [docs/report.md](docs/report.md).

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
