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
forecast with a linear regression and a LightGBM regression. It also evaluates
LightGBM P10/P50/P90 forecasts. The first 60 days form the minimum training
history; 22 later folds cover 7,320 hourly observations from 2025-03-02 through
2025-12-31. Day-cluster bootstrap intervals use 1,000 resamples and seed 42.

LightGBM reduced out-of-fold MAE from 1,645.47 MW for the Elexon baseline to
1,284.43 MW, corresponding to a measured MAE skill score of 21.9%. The
nominal 80% P10–P90 interval covered 60.46% of observations (95% bootstrap CI
57.87%–63.02%). This under-coverage is material and is reported as a
limitation, not corrected after the fact.

## 1. Research question and scope

The evaluation asks whether a compact model using archived weather forecasts
and calendar features can improve on the selected Elexon WINDFOR forecast for
hourly GB wind generation. It also asks whether model-generated quantile
forecasts provide calibrated uncertainty intervals.

The comparison is retrospective and uses a single calendar year. The target is
hourly mean wind generation in MW. The Elexon forecast is a baseline rather
than a model input: the linear and LightGBM models use weather and time
features only. Scores measure forecasting error, not financial value. The
project does not estimate imbalance prices, cash-out exposure, dispatch
actions, procurement strategies, or operating reserves.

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
before a record is used.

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
weather-and-time vector. Elexon WINDFOR is not included in the model feature
vector.

The point-forecast comparison includes:

1. **Elexon WINDFOR:** the latest hourly forecast published at or before the
   D-1 11:00 UTC cutoff.
2. **Linear regression:** a scikit-learn `LinearRegression` fit on the
   weather-and-time feature vector, included as a sanity-check model.
3. **LightGBM regression:** a LightGBM regressor using 150 estimators,
   learning rate 0.05, maximum depth 5, 15 leaves, minimum child sample count
   20, one CPU thread, and seed 42.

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
the training history. This produces 22 chronological folds. The final block
contains the remaining 11 days. No test day is used to train the model that
predicts it.

The 60-day warmup covers 1,440 hourly observations. The evaluated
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
- **Skill score:** `1 - model error / Elexon WINDFOR error`, computed for MAE
  and RMSE. Positive values indicate lower error than the Elexon baseline.

Confidence intervals are percentile intervals from 1,000 bootstrap
replicates. Resampling is by delivery day, retaining the 24-hour grouping and
therefore avoiding an independence assumption across hours within a day.
Quantile pinball loss, interval coverage, and interval width use the same
day-cluster approach. Coverage is the share of actuals between P10 and P90;
the nominal central interval is 80%.

## 5. Results

### 5.1 Point forecasts

| Forecast | MAE (MW), 95% CI | RMSE (MW), 95% CI | Mean error (MW), 95% CI | MAE skill vs. WINDFOR |
|---|---:|---:|---:|---:|
| Elexon WINDFOR | 1,645.47 [1,509.55, 1,780.28] | 2,175.16 [2,012.10, 2,338.33] | -1,233.50 [-1,396.55, -1,065.45] | Baseline |
| Linear regression | 1,437.76 [1,376.01, 1,502.36] | 1,796.61 [1,719.64, 1,871.00] | +286.48 [152.80, 420.66] | 12.6% [3.8%, 20.1%] |
| LightGBM regression | 1,284.43 [1,223.61, 1,341.72] | 1,633.41 [1,557.04, 1,706.58] | +119.93 [1.14, 238.71] | 21.9% [14.2%, 28.7%] |

LightGBM had the lowest measured MAE and RMSE of these three forecasts on the
out-of-fold observations. The baseline's mean error was negative, indicating
an average over-forecast relative to actual generation on this sample. The
linear model's mean error was positive, while LightGBM's was closer to zero.
These are retrospective scores for this specific year, data vintage, and
feature sample; they do not establish that the models will outperform in a
future year or in live operation.

### 5.2 Quantile forecasts

| Quantile metric | Estimate | 95% day-bootstrap CI |
|---|---:|---:|
| P10 pinball loss | 303.46 MW | [286.01, 321.71] MW |
| P50 pinball loss | 651.31 MW | [622.67, 680.77] MW |
| P90 pinball loss | 350.96 MW | [324.86, 382.01] MW |
| P10–P90 interval coverage | 60.46% | [57.87%, 63.02%] |
| Mean P10–P90 interval width | 3,089.90 MW | [3,016.31, 3,160.19] MW |

Two hundred out of 7,320 evaluated hourly rows required reordering of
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
4. **Quantile calibration:** observed 80% interval coverage is about 60%.
   Crossing correction ensures order but does not calibrate interval width.
5. **Model selection:** hyperparameters are fixed rather than selected through
   nested temporal tuning. Additional feature engineering or tuning requires
   a separate validation design to avoid adapting to the reported test
   results.
6. **Outcome scope:** generation forecast error is not a market-price,
   dispatch, procurement, or financial-risk evaluation.
7. **Availability evidence:** FUELHH actuals are target outcomes, not
   delivery-day predictors. The selected Elexon forecasts are filtered by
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

On the archived 2025 test period, the weather-driven LightGBM point model
outperformed the selected Elexon WINDFOR baseline by 21.9% in MAE skill
score, with a lower RMSE as well. This result is promising but limited to a
single year and five unweighted weather sample points. The quantile analysis
also identified a material calibration problem: the nominal central 80%
interval covered only 60.46% of observations. Both findings, including the
under-coverage and the weather publication-time evidence limitation, should
remain visible in any portfolio presentation.
