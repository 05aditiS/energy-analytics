# GB Wind Day-Ahead Forecast Evaluation

- **Evaluation period:** 2025-01-01 to 2025-12-31
- **Out-of-fold period:** 2025-03-02 to 2025-12-31
- **Cutoff:** D-1 11:00 UTC
- **Status:** retrospective research evaluation; not an operational forecast

## Abstract

This project evaluates hourly GB wind-generation forecasts against observed
wind generation over calendar year 2025. It combines Elexon FUELHH actuals and
WINDFOR forecasts with archived ECMWF IFS single-run weather forecasts. All
selected Elexon forecast publications are checked against the D-1 11:00 UTC
decision cutoff. Weather inputs use the D-1 00:00 UTC model run, with a
conservative run-plus-six-hour availability estimate checked against that
cutoff. The weather API does not provide historical per-run publication
timestamps, so this is a documented availability estimate rather than exact
publication telemetry.

An expanding-window, rolling-origin evaluation compares the eligible Elexon
forecast with a trailing seven-day bias correction, a fold-trained linear
recalibration, weather-only linear and LightGBM models, and a weather-plus-
WINDFOR LightGBM model. It also evaluates weather-only LightGBM P10/P50/P90
forecasts. The first 60 days form the minimum training history; 22 later folds
cover 7,320 hourly observations from 2025-03-02 through 2025-12-31. Day-cluster
bootstrap intervals use 1,000 resamples and seed 42.

The weather-plus-WINDFOR model achieved 994.27 MW MAE, a 39.6% skill score
against raw WINDFOR and 13.1% against WINDFOR linearly recalibrated within each
training fold. Weather-only LightGBM had 1,295.77 MW MAE, and the recalibrated
WINDFOR baseline had 1,143.83 MW MAE. On this test period, the weather-only
model did not outperform the recalibrated official forecast, while adding the
eligible WINDFOR forecast as a hybrid feature did. The nominal 80% weather-only
P10–P90 interval covered 60.19% of observations (95% bootstrap CI
57.75%–62.72%); this under-coverage remains a material limitation.

## 1. Research question and scope

The evaluation asks whether archived weather forecasts add value beyond the
selected Elexon WINDFOR forecast, including beyond a simple training-fold
linear recalibration, for hourly GB wind generation. It also asks whether
model-generated quantile forecasts provide calibrated uncertainty intervals.

The comparison is retrospective and uses a single calendar year. The target is
hourly mean wind generation in MW. The weather-only models use weather and
time features; the hybrid model also uses the eligible WINDFOR forecast.
Baseline-only comparators include raw WINDFOR, a seven-day trailing bias
correction, and a WINDFOR linear recalibration fit on each training fold.
Scores measure forecasting error, not financial value. The project does not
estimate imbalance prices, cash-out exposure, dispatch actions, procurement
strategies, or operating reserves.

## 2. Data and provenance

### 2.1 Actual generation and Elexon forecasts

FUELHH actual generation and WINDFOR forecast records were retrieved from the
public Elexon Insights Solution API. Requests are split into seven-day
intervals; source files and SHA-256 checksums are recorded in manifests. The
FUELHH archive contains 17,520 half-hour records for 2025. The WINDFOR archive
also includes the preceding publication day so that delivery on 2025-01-01 can
be evaluated using a D-1 forecast.

FUELHH is half-hourly while WINDFOR is hourly. The alignment layer creates an
hourly actual only when both constituent FUELHH half-hours are present; it
matches that hourly actual with the eligible WINDFOR forecast for the hour.
The benchmark contained 8,760 comparable hourly records before the initial
training-history period was set aside. There were no missing comparable hours
in the 2025 benchmark input.

The Elexon alignment selects the latest forecast publication time less than
or equal to the D-1 11:00 UTC cutoff. Forecasts after the cutoff are not
eligible. The selected publish time is checked again by the evaluation service
before a record is used. FUELHH actual `publishTime` values are preserved
during ingestion and alignment. The hourly actual's availability time is the
later publication time of its two half-hour records. For each fold, training
targets are limited to actuals published by the first test day's D-1 11:00 UTC
cutoff. The seven-day bias correction similarly uses only past actuals that
were published by the applicable forecast cutoff; unavailable hours are not
used.

### 2.2 Weather forecasts

Weather data comes from the Open-Meteo Single Runs API for ECMWF IFS, not from
reanalysis. For delivery day D, the archive stores the model's 00:00 UTC run
from D-1 and 24 valid UTC hours with forecast leads 24–47. The five fixed
regional sample points are south-west, East Anglia, Irish Sea, north-east, and
Scotland. They are unweighted and are not intended to represent
capacity-weighted wind-farm locations.

Each delivery-day file records its model, run initialization, weather valid
times, requested and returned grid coordinates, units, cutoff, availability
basis, and checksum. The archive comprises 365 files and 43,800
location-hour records. The evaluation service validates the source/model
identity, expected D-1 run, 24-hour coverage, forecast lead, units, and daily
cutoff metadata before constructing features.

**Availability limitation.** The historical archive does not expose an exact
publication timestamp for each run. The project uses the conservative
six-hour estimate recorded in the archive manifest: a D-1 00:00 UTC
initialization implies an estimated availability of D-1 06:00 UTC, compared
with the D-1 11:00 UTC cutoff. The stored run initialization is exact; the
per-date publication time is not. Results therefore satisfy the cutoff check
under the documented availability convention, but should not be described as
having exact historical release-time proof.

### 2.3 Source files

- FUELHH manifest:
  [`manifest_2025-01-01_2025-12-31.json`](../backend/data/raw/manifest_2025-01-01_2025-12-31.json)
- WINDFOR manifest:
  [`manifest_windfor_2024-12-31_2025-12-31.json`](../backend/data/validated_windfor_2025/manifest_windfor_2024-12-31_2025-12-31.json)
- ECMWF IFS manifest:
  [`manifest_nwp_2025-01-01_2025-12-31.json`](../backend/data/validated_nwp_2025/manifest_nwp_2025-01-01_2025-12-31.json)

The source endpoints are the [Elexon Insights Solution API](https://data.elexon.co.uk/bmrs/api/v1/datasets),
[Open-Meteo Single Runs API documentation](https://open-meteo.com/en/docs/single-runs-api),
and [Open-Meteo model updates documentation](https://open-meteo.com/en/docs/model-updates).

## 3. Feature construction and models

For each hourly observation, the feature vector contains five variables for
each of the five weather sample points: 100 m wind speed, squared wind speed,
sine and cosine of wind direction, and 2 m temperature. Four cyclic calendar
features represent UTC hour and day of year. The result is a 29-feature
weather-and-time vector. The weather-only models use these features. The
hybrid model adds the eligible WINDFOR forecast as a thirtieth feature.

The point-forecast comparison includes:

1. **Elexon WINDFOR:** the latest hourly forecast published at or before the
   D-1 11:00 UTC cutoff.
2. **WINDFOR + 7-day bias correction:** add the average daily WINDFOR error
   over D-8 through D-2 to the D forecast. The window excludes D-1, D, and
   all future delivery days.
3. **WINDFOR linear recalibration:** fit `actual = intercept + slope ×
   WINDFOR` on each fold's training days, then apply that fit to the test fold.
4. **Linear regression:** a scikit-learn `LinearRegression` fit on the
   weather-and-time feature vector, included as a sanity-check model.
5. **Weather-only LightGBM regression:** a LightGBM regressor using 150 estimators,
   learning rate 0.05, maximum depth 5, 15 leaves, minimum child sample count
   20, one CPU thread, and seed 42.
6. **Weather-plus-WINDFOR LightGBM:** the same LightGBM settings and folds,
   with the eligible WINDFOR forecast added to the weather-and-time inputs.

The bias-correction baseline is computed separately for each test delivery
day from only the preceding seven specified days. A missing day in that exact
history window is an evaluation error, rather than silently shortening the
lookback. Linear recalibration and the hybrid model are refit from each fold's
training data only. All forecast variants are evaluated on the same held-out
hours and day-bootstrap samples.

Three additional LightGBM models use quantile objectives at alpha 0.1, 0.5,
and 0.9 to estimate P10, P50, and P90. Quantile predictions can cross. For
scoring, the three predictions for an hour are sorted into ascending order;
the number of hourly rows needing this correction is reported. The
pinball-loss scores are computed from the corrected predictions.

No tuning was performed against the held-out folds. Point forecasts use the
regression objective; quantile heads use their corresponding quantile
objectives. The random seed is fixed at 42 for model fits and bootstrap
resampling.

## 4. Validation and metrics

The evaluation uses expanding-window rolling-origin validation, with each
split defined by delivery day rather than by individual hour. The first 60
comparable days provide the initial training history. Subsequent test blocks
contain up to 14 consecutive days; after each fold, those days are added to
the training history. Training labels for each fold are additionally filtered
to those whose FUELHH actual publication time is at or before the first test
day's D-1 11:00 UTC cutoff. The model remains fixed during each test block.
This produces 22 chronological folds. The final block contains the remaining
11 days. No unavailable or test-day actual is used to train a fold model.

The 60-calendar-day warmup contains 1,427 hourly training observations
available by the first test day's cutoff. The evaluated
out-of-fold interval is 2025-03-02 through 2025-12-31: 305 days and 7,320
hours. No comparable hours were excluded for missing actuals or eligible
baseline forecasts. The analysis range in the API remains the full
2025-01-01 to 2025-12-31 input range; the warmup interval is not part of the
reported out-of-fold scores.

Point metrics use error `actual - forecast`:

- **MAE:** mean absolute error in MW.
- **RMSE:** square root of mean squared error in MW.
- **Mean error (bias):** average signed error in MW; negative values mean
  forecasts are higher than actual generation on average.
- **Skill score:** `1 - model error / reference error`, computed for MAE and
  RMSE against both raw WINDFOR and fold-trained linearly recalibrated
  WINDFOR. Positive values indicate lower error than the named reference;
  reference models have zero skill against themselves.

Confidence intervals are percentile intervals from 1,000 bootstrap
replicates. Resampling is by delivery day, retaining the 24-hour grouping and
therefore avoiding an independence assumption across hours within a day.
Quantile pinball loss, interval coverage, and interval width use the same
day-cluster approach. Coverage is the share of actuals between P10 and P90;
the nominal central interval is 80%.

## 5. Results

### 5.1 Point forecasts

| Forecast | MAE (MW), 95% CI | RMSE (MW), 95% CI | Mean error (MW), 95% CI |
|---|---:|---:|---:|
| Elexon WINDFOR | 1,645.47 [1,509.55, 1,780.28] | 2,175.16 [2,012.10, 2,338.33] | -1,233.50 [-1,396.55, -1,065.45] |
| WINDFOR + 7-day bias correction | 1,439.92 [1,344.08, 1,538.27] | 1,852.24 [1,727.47, 1,979.47] | +27.70 [-153.22, 207.65] |
| WINDFOR linear recalibration | 1,143.83 [1,066.81, 1,220.08] | 1,505.97 [1,409.19, 1,600.60] | +71.37 [-64.73, 200.62] |
| Weather-only linear regression | 1,446.13 [1,382.61, 1,512.39] | 1,805.73 [1,729.74, 1,882.07] | +318.86 [181.64, 453.10] |
| Weather-only LightGBM | 1,295.77 [1,237.59, 1,354.69] | 1,640.70 [1,565.14, 1,714.48] | +125.40 [4.00, 244.36] |
| LightGBM weather + WINDFOR | 994.27 [936.30, 1,054.06] | 1,310.10 [1,235.14, 1,389.47] | +82.13 [-19.31, 187.29] |

Skill scores use `1 - model error / reference error`; values are percentages.
All intervals are 95% day-cluster bootstrap confidence intervals.

| Forecast | MAE skill vs. raw WINDFOR | RMSE skill vs. raw WINDFOR | MAE skill vs. recalibrated WINDFOR | RMSE skill vs. recalibrated WINDFOR |
|---|---:|---:|---:|---:|
| Elexon WINDFOR | 0.0% [0.0, 0.0] | 0.0% [0.0, 0.0] | -43.9% [-54.6, -32.7] | -44.4% [-54.8, -33.6] |
| WINDFOR + 7-day bias correction | 12.5% [5.8, 18.6] | 14.8% [9.5, 19.5] | -25.9% [-34.6, -17.3] | -23.0% [-30.9, -15.6] |
| WINDFOR linear recalibration | 30.5% [24.6, 35.3] | 30.8% [25.1, 35.4] | 0.0% [0.0, 0.0] | 0.0% [0.0, 0.0] |
| Weather-only linear regression | 12.1% [3.0, 19.8] | 17.0% [8.9, 23.7] | -26.4% [-36.1, -17.7] | -19.9% [-28.7, -12.0] |
| Weather-only LightGBM | 21.3% [13.4, 27.9] | 24.6% [17.4, 30.6] | -13.3% [-21.8, -6.2] | -8.9% [-16.5, -2.1] |
| LightGBM weather + WINDFOR | 39.6% [34.6, 44.1] | 39.8% [34.8, 44.3] | 13.1% [8.9, 17.1] | 13.0% [8.4, 17.2] |

The hybrid model had the lowest measured point error. It improved MAE by
13.1% over the fold-trained linear recalibration (95% CI 8.9%–17.1%), which
is evidence of added value beyond simply correcting WINDFOR's scale and
intercept on this out-of-fold sample. Weather-only LightGBM did not beat that
recalibrated baseline: its MAE skill was -13.3%. These retrospective results
remain specific to this one year, archive vintage, and five unweighted
weather sample points; they do not establish future or live performance.

### 5.2 Quantile forecasts

| Quantile metric | Estimate | 95% day-bootstrap CI |
|---|---:|---:|
| P10 pinball loss | 301.12 MW | [283.93, 318.21] MW |
| P50 pinball loss | 663.96 MW | [634.37, 693.02] MW |
| P90 pinball loss | 357.24 MW | [329.48, 390.20] MW |
| P10–P90 interval coverage | 60.19% | [57.75%, 62.72%] |
| Mean P10–P90 interval width | 3,052.08 MW | [2,978.67, 3,120.93] MW |

One hundred eighty-nine out of 7,320 evaluated hourly rows required reordering of
crossed quantiles. The resulting P10–P90 interval covered materially fewer
observations than its nominal 80% level; the entire reported confidence
interval is below 80%. This indicates under-calibration. No post-hoc
calibration was applied, and the interval should not be presented as an
80%-reliable operational range.

## 6. Limitations and interpretation

1. **Weather publication times:** exact historical per-run publication
   telemetry is not available. The cutoff check is based on the documented
   conservative six-hour distribution estimate, not exact release logs.
2. **Spatial representation:** five fixed points are unweighted. They are not
   wind-farm locations, do not reflect installed capacity, and may not
   represent national generation.
3. **Time coverage:** the benchmark covers one year. The first 60 days are
   training-only, leaving 305 test days. Seasonal behaviour and year-to-year
   generalization need further evaluation.
4. **Quantile calibration:** observed 80% weather-only interval coverage is about 60%.
   Crossing correction ensures order but does not calibrate interval width.
5. **Actual revisions:** FUELHH `publishTime` is retained and actual values
   are cutoff-filtered, but the archive contains one retrieved version per
   period rather than a full history of later revisions. The evaluation can
   prove availability of the archived version, not that it was the final
   value known at every historical decision time.
6. **Model selection:** hyperparameters are fixed rather than selected through
   nested temporal tuning. Additional feature engineering or tuning requires
   a separate validation design to avoid adapting to the reported test
   results.
7. **Outcome scope:** generation forecast error is not a market-price,
   dispatch, procurement, or financial-risk evaluation.
8. **Availability evidence:** FUELHH actuals are target outcomes and are used
   for training only after their recorded publish times. The selected Elexon
   forecasts are filtered by
   publication time. Weather inputs are archived D-1 forecasts, checked
   against the conservative availability convention. Any stronger claim
   requires per-run historical publication telemetry.

## 7. Reproducibility

The backend benchmark endpoint is `GET /api/evaluation/benchmark`. The
dashboard runs it on demand. To reproduce the local 2025 configuration, set
`ANALYSIS_START=2025-01-01`, `ANALYSIS_END=2025-12-31`,
`RAW_DATA_DIR=data/raw`,
`WINDFOR_DATA_DIR=data/validated_windfor_2025`,
`NWP_DATA_DIR=data/validated_nwp_2025`, and a local
`DATABASE_PATH` before ingesting. The benchmark response includes the
analysis and out-of-fold date ranges, fold boundaries, seed, warmup hours,
availability note, metrics, and confidence intervals.

Source retrieval and cutoff checks are implemented in
[`download_elexon_2025.py`](../backend/scripts/download_elexon_2025.py) and
[`download_open_meteo_runs.py`](../backend/scripts/download_open_meteo_runs.py).
Hourly alignment is implemented in
[`alignment.py`](../backend/app/services/alignment.py); model fitting and
scoring are in
[`evaluation.py`](../backend/app/services/evaluation.py). Tests cover hourly
alignment, publication cutoff rejection, NWP run availability validation,
chronological folds, seeded confidence intervals, and API response shape.

## Conclusion

On the archived 2025 test period, the weather-plus-WINDFOR LightGBM model
achieved 994.27 MW MAE and 1,310.10 MW RMSE. Its MAE skill was 39.6% against
raw WINDFOR and 13.1% against fold-trained linear recalibration. The
weather-only LightGBM did not beat the recalibrated official forecast. These
results are limited to one year and five unweighted weather sample points.
The quantile analysis also identified material under-coverage: the nominal
central 80% weather-only interval covered 60.19% of observations. The
under-coverage and weather publication-time evidence limitation should remain
visible in any portfolio presentation.
