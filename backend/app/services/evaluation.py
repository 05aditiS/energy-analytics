"""Rolling-origin benchmark for weather-driven day-ahead wind forecasts."""

import json
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
from lightgbm import LGBMRegressor
from sklearn.linear_model import LinearRegression

from app.config import NWP_DATA_DIR
from app.services.alignment import AlignmentService, compute_day_ahead_cutoff


EXPECTED_REGIONS = {
    "east_anglia",
    "irish_sea",
    "north_east",
    "scotland",
    "south_west",
}
AVAILABILITY_NOTE = (
    "ECMWF IFS D-1 00:00 UTC run; availability uses the conservative run+6h "
    "estimate (D-1 06:00 UTC) versus the D-1 11:00 UTC cutoff. Historical "
    "per-run publication timestamps are not exposed by the archive."
)
BOOTSTRAP_CONFIDENCE_LEVELS = (2.5, 97.5)


class EvaluationDataError(RuntimeError):
    """Raised when an input source is missing, malformed, or fails cutoff checks."""


@dataclass(frozen=True)
class _Observation:
    delivery_date: date
    actual_publish_time: datetime
    features: List[float]
    actual_mw: float
    elexon_forecast_mw: float


def _parse_utc(value: str, field: str, delivery_date: date) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise EvaluationDataError(
            f"{delivery_date}: invalid {field} timestamp {value!r}"
        ) from exc
    if parsed.tzinfo is None:
        raise EvaluationDataError(f"{delivery_date}: {field} timestamp is not timezone-aware")
    return parsed.astimezone(timezone.utc)


def _finite_float(value: Any, field: str, delivery_date: date) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise EvaluationDataError(
            f"{delivery_date}: invalid {field} value {value!r}"
        ) from exc
    if not math.isfinite(result):
        raise EvaluationDataError(f"{delivery_date}: non-finite {field} value {value!r}")
    return result


class EvaluationService:
    """Compare eligible Elexon forecasts with linear and LightGBM models."""

    def __init__(
        self,
        aligner: Optional[AlignmentService] = None,
        nwp_data_dir: Optional[Path | str] = None,
    ):
        self.aligner = aligner or AlignmentService()
        self.nwp_data_dir = Path(nwp_data_dir) if nwp_data_dir else NWP_DATA_DIR

    def benchmark(
        self,
        minimum_training_days: int = 60,
        test_block_days: int = 14,
        bootstrap_samples: int = 1000,
        random_seed: int = 42,
    ) -> Dict[str, Any]:
        """Return out-of-fold scores and day-cluster bootstrap intervals."""
        if minimum_training_days < 1:
            raise ValueError("minimum_training_days must be at least 1")
        if test_block_days < 1:
            raise ValueError("test_block_days must be at least 1")
        if bootstrap_samples < 1:
            raise ValueError("bootstrap_samples must be at least 1")
        if random_seed < 0:
            raise ValueError("random_seed must be non-negative")

        aligned_records = self.aligner.get_all_hourly_aligned_periods()
        if not aligned_records:
            raise EvaluationDataError("No hourly aligned records are available for evaluation")

        feature_cache: Dict[date, Dict[int, List[float]]] = {}
        observations: List[_Observation] = []
        excluded_hours = 0
        all_dates: List[date] = []

        for record in aligned_records:
            delivery_date = date.fromisoformat(record.startTime[:10])
            all_dates.append(delivery_date)
            if delivery_date not in feature_cache:
                feature_cache[delivery_date] = self._load_daily_features(delivery_date)

            cutoff = datetime.fromisoformat(
                compute_day_ahead_cutoff(delivery_date).replace("Z", "+00:00")
            )
            if record.forecastPublishTime is not None:
                publish_time = _parse_utc(
                    record.forecastPublishTime, "WINDFOR publish time", delivery_date
                )
                if publish_time > cutoff:
                    raise EvaluationDataError(
                        f"{delivery_date}: WINDFOR forecast published after cutoff"
                    )

            if record.actualMW is None or record.forecastMW is None:
                excluded_hours += 1
                continue
            if record.actualPublishTime is None:
                raise EvaluationDataError(
                    f"{delivery_date}: FUELHH actual is missing its publication time"
                )
            features = feature_cache[delivery_date].get(record.hourUTC)
            if features is None:
                raise EvaluationDataError(
                    f"{delivery_date}: NWP data is missing hour {record.hourUTC}"
                )
            observations.append(
                _Observation(
                    delivery_date=delivery_date,
                    actual_publish_time=_parse_utc(
                        record.actualPublishTime,
                        "FUELHH actual publish time",
                        delivery_date,
                    ),
                    features=features,
                    actual_mw=_finite_float(record.actualMW, "actual generation", delivery_date),
                    elexon_forecast_mw=_finite_float(
                        record.forecastMW, "WINDFOR forecast", delivery_date
                    ),
                )
            )

        by_day: Dict[date, List[_Observation]] = defaultdict(list)
        for observation in observations:
            by_day[observation.delivery_date].append(observation)
        days = sorted(by_day)
        if len(days) <= minimum_training_days:
            raise EvaluationDataError(
                f"Need more than {minimum_training_days} comparable delivery days; "
                f"found {len(days)}"
            )

        actuals: List[float] = []
        elexon_predictions: List[float] = []
        prediction_dates: List[date] = []
        bias_corrected_predictions: List[float] = []
        recalibrated_windfor_predictions: List[float] = []
        linear_predictions: List[float] = []
        lightgbm_predictions: List[float] = []
        hybrid_predictions: List[float] = []
        quantile_predictions: Dict[str, List[float]] = {
            "P10": [],
            "P50": [],
            "P90": [],
        }
        quantile_crossing_hours = 0
        folds: List[Dict[str, Any]] = []
        training_warmup_hours = 0

        origin = minimum_training_days
        while origin < len(days):
            train_days = days[:origin]
            test_days = days[origin : origin + test_block_days]
            first_test_cutoff = datetime.fromisoformat(
                compute_day_ahead_cutoff(test_days[0]).replace("Z", "+00:00")
            )
            training = [
                item
                for day in train_days
                for item in by_day[day]
                if item.actual_publish_time <= first_test_cutoff
            ]
            if not training:
                raise EvaluationDataError(
                    f"{test_days[0]}: no historical FUELHH actuals were published by cutoff"
                )
            available_train_days = sorted(
                {item.delivery_date for item in training}
            )
            if not folds:
                training_warmup_hours = len(training)
            testing = [item for day in test_days for item in by_day[day]]
            x_train = np.asarray([item.features for item in training], dtype=float)
            y_train = np.asarray([item.actual_mw for item in training], dtype=float)
            x_test = np.asarray([item.features for item in testing], dtype=float)
            train_windfor = np.asarray(
                [item.elexon_forecast_mw for item in training], dtype=float
            )
            test_windfor = np.asarray(
                [item.elexon_forecast_mw for item in testing], dtype=float
            )

            bias_corrected_fold_predictions = []
            for delivery_day in test_days:
                recent_bias = self._trailing_windfor_bias(by_day, delivery_day)
                bias_corrected_fold_predictions.extend(
                    item.elexon_forecast_mw + recent_bias
                    for item in by_day[delivery_day]
                )

            windfor_recalibration = LinearRegression()
            windfor_recalibration.fit(train_windfor.reshape(-1, 1), y_train)
            recalibrated_fold_predictions = windfor_recalibration.predict(
                test_windfor.reshape(-1, 1)
            )

            linear_model = LinearRegression()
            linear_model.fit(x_train, y_train)
            linear_fold_predictions = linear_model.predict(x_test)

            lightgbm_model = LGBMRegressor(
                objective="regression",
                n_estimators=150,
                learning_rate=0.05,
                max_depth=5,
                num_leaves=15,
                min_child_samples=20,
                random_state=random_seed,
                n_jobs=1,
                verbosity=-1,
                deterministic=True,
                force_col_wise=True,
            )
            lightgbm_model.fit(x_train, y_train)
            lightgbm_fold_predictions = lightgbm_model.predict(x_test)

            hybrid_x_train = np.column_stack((x_train, train_windfor))
            hybrid_x_test = np.column_stack((x_test, test_windfor))
            hybrid_model = LGBMRegressor(
                objective="regression",
                n_estimators=150,
                learning_rate=0.05,
                max_depth=5,
                num_leaves=15,
                min_child_samples=20,
                random_state=random_seed,
                n_jobs=1,
                verbosity=-1,
                deterministic=True,
                force_col_wise=True,
            )
            hybrid_model.fit(hybrid_x_train, y_train)
            hybrid_fold_predictions = hybrid_model.predict(hybrid_x_test)

            quantile_fold_predictions = []
            for alpha in (0.1, 0.5, 0.9):
                quantile_model = LGBMRegressor(
                    objective="quantile",
                    alpha=alpha,
                    n_estimators=150,
                    learning_rate=0.05,
                    max_depth=5,
                    num_leaves=15,
                    min_child_samples=20,
                    random_state=random_seed,
                    n_jobs=1,
                    verbosity=-1,
                    deterministic=True,
                    force_col_wise=True,
                )
                quantile_model.fit(x_train, y_train)
                quantile_fold_predictions.append(quantile_model.predict(x_test))

            raw_quantiles = np.column_stack(quantile_fold_predictions)
            quantile_crossing_hours += int(
                np.any(raw_quantiles[:, :-1] > raw_quantiles[:, 1:], axis=1).sum()
            )
            ordered_quantiles = np.sort(raw_quantiles, axis=1)

            for index, (
                item,
                linear_prediction,
                lightgbm_prediction,
                hybrid_prediction,
            ) in enumerate(
                zip(
                    testing,
                    linear_fold_predictions,
                    lightgbm_fold_predictions,
                    hybrid_fold_predictions,
                )
            ):
                actuals.append(item.actual_mw)
                elexon_predictions.append(item.elexon_forecast_mw)
                prediction_dates.append(item.delivery_date)
                bias_corrected_predictions.append(
                    float(bias_corrected_fold_predictions[index])
                )
                recalibrated_windfor_predictions.append(
                    float(recalibrated_fold_predictions[index])
                )
                linear_predictions.append(float(linear_prediction))
                lightgbm_predictions.append(float(lightgbm_prediction))
                hybrid_predictions.append(float(hybrid_prediction))
                for quantile_index, quantile_name in enumerate(("P10", "P50", "P90")):
                    quantile_predictions[quantile_name].append(
                        float(ordered_quantiles[index, quantile_index])
                    )

            folds.append(
                {
                    "trainStartDate": available_train_days[0].isoformat(),
                    "trainEndDate": available_train_days[-1].isoformat(),
                    "testStartDate": test_days[0].isoformat(),
                    "testEndDate": test_days[-1].isoformat(),
                    "trainDays": len(available_train_days),
                    "testDays": len(test_days),
                }
            )
            origin += len(test_days)

        prediction_arrays = {
            "Elexon WINDFOR": np.asarray(elexon_predictions, dtype=float),
            "WINDFOR + 7-day bias correction": np.asarray(
                bias_corrected_predictions, dtype=float
            ),
            "WINDFOR linear recalibration": np.asarray(
                recalibrated_windfor_predictions, dtype=float
            ),
            "Linear regression": np.asarray(linear_predictions, dtype=float),
            "LightGBM": np.asarray(lightgbm_predictions, dtype=float),
            "LightGBM weather + WINDFOR": np.asarray(
                hybrid_predictions, dtype=float
            ),
        }
        model_metrics = self._bootstrap_metrics(
            np.asarray(actuals, dtype=float),
            prediction_arrays,
            prediction_dates,
            bootstrap_samples,
            random_seed,
        )
        quantile_metrics = self._bootstrap_quantile_metrics(
            np.asarray(actuals, dtype=float),
            {
                name: np.asarray(values, dtype=float)
                for name, values in quantile_predictions.items()
            },
            prediction_dates,
            bootstrap_samples,
            random_seed,
            quantile_crossing_hours,
        )

        return {
            "analysisStartDate": min(all_dates).isoformat(),
            "analysisEndDate": max(all_dates).isoformat(),
            "outOfFoldStartDate": folds[0]["testStartDate"],
            "outOfFoldEndDate": folds[-1]["testEndDate"],
            "trainingScheme": "Expanding-window rolling origin, split by delivery day",
            "featureSet": (
                "Per-location 100 m wind speed and squared speed, cyclic wind direction, "
                "2 m temperature for five unweighted regional points, plus cyclic UTC hour "
                "and day of year; eligible WINDFOR is a baseline and is added as a feature "
                "only for the hybrid model."
            ),
            "cutoffRule": "D-1 11:00 UTC; selected WINDFOR publish time must be at or before cutoff",
            "nwpAvailabilityNote": AVAILABILITY_NOTE,
            "randomSeed": random_seed,
            "bootstrapSamples": bootstrap_samples,
            "minimumTrainingDays": minimum_training_days,
            "trainingWarmupHours": training_warmup_hours,
            "testBlockDays": test_block_days,
            "foldCount": len(folds),
            "evaluatedHours": len(actuals),
            "evaluatedDays": len(set(prediction_dates)),
            "excludedHours": excluded_hours,
            "folds": folds,
            "models": model_metrics,
            "quantileEvaluation": quantile_metrics,
        }

    def _load_daily_features(self, delivery_date: date) -> Dict[int, List[float]]:
        path = self.nwp_data_dir / f"nwp_{delivery_date.isoformat()}.json"
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise EvaluationDataError(f"Missing NWP archive file: {path}") from exc
        except json.JSONDecodeError as exc:
            raise EvaluationDataError(f"Invalid NWP JSON file: {path}") from exc

        expected_run = datetime.combine(
            delivery_date - timedelta(days=1), time.min, tzinfo=timezone.utc
        )
        expected_available = expected_run + timedelta(hours=6)
        expected_cutoff = datetime.fromisoformat(
            compute_day_ahead_cutoff(delivery_date).replace("Z", "+00:00")
        )
        if not isinstance(document, dict) or (
            document.get("source") != "Open-Meteo Single Runs API"
            or document.get("model") != "ecmwf_ifs"
            or document.get("delivery_date") != delivery_date.isoformat()
        ):
            raise EvaluationDataError(f"{delivery_date}: unexpected NWP source or run metadata")
        run_init = _parse_utc(
            document.get("run_init_utc"), "NWP run initialization", delivery_date
        )
        available_by = _parse_utc(
            document.get("conservative_available_by_utc"),
            "NWP conservative availability",
            delivery_date,
        )
        cutoff = _parse_utc(document.get("cutoff_utc"), "NWP cutoff", delivery_date)
        if run_init > cutoff or available_by > cutoff:
            raise EvaluationDataError(f"{delivery_date}: NWP availability is after the D-1 cutoff")
        if (
            run_init != expected_run
            or available_by != expected_available
            or cutoff != expected_cutoff
        ):
            raise EvaluationDataError(
                f"{delivery_date}: NWP run metadata does not match the D-1 schedule"
            )

        locations = document.get("locations")
        if not isinstance(locations, list) or len(locations) != len(EXPECTED_REGIONS):
            raise EvaluationDataError(f"{delivery_date}: expected five NWP sample locations")
        if any(not isinstance(location, dict) for location in locations):
            raise EvaluationDataError(f"{delivery_date}: malformed NWP sample location")
        regions = [location.get("region") for location in locations]
        if (
            any(not isinstance(region, str) for region in regions)
            or len(set(regions)) != len(regions)
            or set(regions) != EXPECTED_REGIONS
        ):
            raise EvaluationDataError(f"{delivery_date}: NWP sample locations do not match archive")
        if document.get("units") != {
            "wind_speed_100m": "m/s",
            "wind_direction_100m": "degrees",
            "temperature_2m": "degrees_C",
        }:
            raise EvaluationDataError(f"{delivery_date}: unexpected NWP variable units")

        hourly_by_region: Dict[str, Dict[int, Dict[str, Any]]] = {}
        for location in sorted(locations, key=lambda item: item["region"]):
            region = location["region"]
            records = location.get("records")
            if not isinstance(records, list) or len(records) != 24:
                raise EvaluationDataError(
                    f"{delivery_date}: {region} must contain 24 hourly records"
                )
            if any(not isinstance(record, dict) for record in records):
                raise EvaluationDataError(f"{delivery_date}: malformed NWP record for {region}")
            hourly: Dict[int, Dict[str, Any]] = {}
            for record in records:
                hour = record.get("hour_utc")
                if not isinstance(hour, int) or not 0 <= hour <= 23 or hour in hourly:
                    raise EvaluationDataError(
                        f"{delivery_date}: invalid or duplicate NWP hour for {region}"
                    )
                valid_time = _parse_utc(
                    record.get("valid_time_utc"), "NWP valid time", delivery_date
                )
                if valid_time != datetime.combine(
                    delivery_date, time(hour=hour), tzinfo=timezone.utc
                ):
                    raise EvaluationDataError(f"{delivery_date}: NWP valid time/hour mismatch")
                if record.get("lead_hours") != 24 + hour:
                    raise EvaluationDataError(f"{delivery_date}: unexpected NWP forecast lead")
                hourly[hour] = record
            if set(hourly) != set(range(24)):
                raise EvaluationDataError(f"{delivery_date}: {region} is missing NWP hours")
            hourly_by_region[region] = hourly

        features_by_hour: Dict[int, List[float]] = {}
        for hour in range(24):
            features: List[float] = []
            for region in sorted(EXPECTED_REGIONS):
                record = hourly_by_region[region][hour]
                wind_speed = _finite_float(
                    record.get("wind_speed_100m"), "wind speed", delivery_date
                )
                wind_direction = _finite_float(
                    record.get("wind_direction_100m"), "wind direction", delivery_date
                )
                temperature = _finite_float(
                    record.get("temperature_2m"), "temperature", delivery_date
                )
                direction_radians = math.radians(wind_direction)
                features.extend(
                    (
                        wind_speed,
                        wind_speed * wind_speed,
                        math.sin(direction_radians),
                        math.cos(direction_radians),
                        temperature,
                    )
                )

            hour_angle = 2 * math.pi * hour / 24
            days_in_year = 366 if _is_leap_year(delivery_date.year) else 365
            year_angle = (
                2 * math.pi * (delivery_date.timetuple().tm_yday - 1) / days_in_year
            )
            features.extend(
                (
                    math.sin(hour_angle),
                    math.cos(hour_angle),
                    math.sin(year_angle),
                    math.cos(year_angle),
                )
            )
            features_by_hour[hour] = features
        return features_by_hour

    @staticmethod
    def _trailing_windfor_bias(
        by_day: Dict[date, List[_Observation]], delivery_date: date
    ) -> float:
        """Average available daily WINDFOR error for D-8 through D-2."""
        history_days = [
            delivery_date - timedelta(days=offset)
            for offset in range(8, 1, -1)
        ]
        cutoff = datetime.fromisoformat(
            compute_day_ahead_cutoff(delivery_date).replace("Z", "+00:00")
        )
        daily_errors = []
        for day in history_days:
            available_observations = [
                item
                for item in by_day.get(day, [])
                if item.actual_publish_time <= cutoff
            ]
            if not available_observations:
                raise EvaluationDataError(
                    f"{delivery_date}: no available WINDFOR bias observations for {day}"
                )
            daily_errors.append(
                float(
                    np.mean(
                        [
                            item.actual_mw - item.elexon_forecast_mw
                            for item in available_observations
                        ]
                    )
                )
            )
        return float(np.mean(daily_errors))

    @staticmethod
    def _bootstrap_metrics(
        actuals: np.ndarray,
        predictions: Dict[str, np.ndarray],
        prediction_dates: Sequence[date],
        bootstrap_samples: int,
        random_seed: int,
    ) -> List[Dict[str, Any]]:
        if actuals.size == 0:
            raise EvaluationDataError("No comparable out-of-fold hours are available")

        dates = sorted(set(prediction_dates))
        indices_by_day = [
            np.asarray(
                [index for index, value in enumerate(prediction_dates) if value == day],
                dtype=int,
            )
            for day in dates
        ]
        rng = np.random.default_rng(random_seed)
        bootstrap_values: Dict[str, Dict[str, List[float]]] = {
            name: {
                "mae": [],
                "rmse": [],
                "bias": [],
                "skill_mae_raw": [],
                "skill_rmse_raw": [],
                "skill_mae_recalibrated": [],
                "skill_rmse_recalibrated": [],
            }
            for name in predictions
        }

        def scores(actual: np.ndarray, predicted: np.ndarray) -> tuple[float, float, float]:
            errors = actual - predicted
            return (
                float(np.mean(np.abs(errors))),
                float(np.sqrt(np.mean(np.square(errors)))),
                float(np.mean(errors)),
            )

        def collect(indices: np.ndarray, target: Dict[str, Dict[str, List[float]]]) -> None:
            sample_actuals = actuals[indices]
            raw_mae, raw_rmse, _ = scores(
                sample_actuals, predictions["Elexon WINDFOR"][indices]
            )
            recalibrated_mae, recalibrated_rmse, _ = scores(
                sample_actuals, predictions["WINDFOR linear recalibration"][indices]
            )
            for name, predicted in predictions.items():
                mae, rmse, bias = scores(sample_actuals, predicted[indices])
                target[name]["mae"].append(mae)
                target[name]["rmse"].append(rmse)
                target[name]["bias"].append(bias)
                if raw_mae:
                    target[name]["skill_mae_raw"].append(1 - mae / raw_mae)
                if raw_rmse:
                    target[name]["skill_rmse_raw"].append(1 - rmse / raw_rmse)
                if recalibrated_mae:
                    target[name]["skill_mae_recalibrated"].append(
                        1 - mae / recalibrated_mae
                    )
                if recalibrated_rmse:
                    target[name]["skill_rmse_recalibrated"].append(
                        1 - rmse / recalibrated_rmse
                    )

        all_indices = np.arange(actuals.size)
        point_values = {
            name: {key: [] for key in values}
            for name, values in bootstrap_values.items()
        }
        collect(all_indices, point_values)

        for _ in range(bootstrap_samples):
            selected_days = rng.integers(0, len(dates), size=len(dates))
            sample_indices = np.concatenate(
                [indices_by_day[index] for index in selected_days]
            )
            collect(sample_indices, bootstrap_values)

        output = []
        for name in predictions:
            values = point_values[name]
            estimates = {
                "maeMW": _estimate(values["mae"][0], bootstrap_values[name]["mae"]),
                "rmseMW": _estimate(values["rmse"][0], bootstrap_values[name]["rmse"]),
                "meanErrorMW": _estimate(values["bias"][0], bootstrap_values[name]["bias"]),
            }
            estimates["skillScoreMAE"] = (
                _estimate(
                    values["skill_mae_raw"][0],
                    bootstrap_values[name]["skill_mae_raw"],
                )
                if values["skill_mae_raw"]
                and bootstrap_values[name]["skill_mae_raw"]
                else None
            )
            estimates["skillScoreRMSE"] = (
                _estimate(
                    values["skill_rmse_raw"][0],
                    bootstrap_values[name]["skill_rmse_raw"],
                )
                if values["skill_rmse_raw"]
                and bootstrap_values[name]["skill_rmse_raw"]
                else None
            )
            estimates["skillScoreMAEVsRecalibrated"] = (
                _estimate(
                    values["skill_mae_recalibrated"][0],
                    bootstrap_values[name]["skill_mae_recalibrated"],
                )
                if values["skill_mae_recalibrated"]
                and bootstrap_values[name]["skill_mae_recalibrated"]
                else None
            )
            estimates["skillScoreRMSEVsRecalibrated"] = (
                _estimate(
                    values["skill_rmse_recalibrated"][0],
                    bootstrap_values[name]["skill_rmse_recalibrated"],
                )
                if values["skill_rmse_recalibrated"]
                and bootstrap_values[name]["skill_rmse_recalibrated"]
                else None
            )
            output.append({"modelName": name, **estimates})
        return output

    @staticmethod
    def _bootstrap_quantile_metrics(
        actuals: np.ndarray,
        predictions: Dict[str, np.ndarray],
        prediction_dates: Sequence[date],
        bootstrap_samples: int,
        random_seed: int,
        quantile_crossing_hours: int,
    ) -> Dict[str, Any]:
        quantile_levels = {"P10": 0.1, "P50": 0.5, "P90": 0.9}
        dates = sorted(set(prediction_dates))
        indices_by_day = [
            np.asarray(
                [index for index, value in enumerate(prediction_dates) if value == day],
                dtype=int,
            )
            for day in dates
        ]
        rng = np.random.default_rng(random_seed)
        bootstrap_values: Dict[str, List[float]] = {
            "P10": [],
            "P50": [],
            "P90": [],
            "coverage": [],
            "width": [],
        }

        def measure(indices: np.ndarray) -> Dict[str, float]:
            sample_actuals = actuals[indices]
            sample_predictions = {
                name: predictions[name][indices] for name in quantile_levels
            }
            results = {}
            for name, level in quantile_levels.items():
                errors = sample_actuals - sample_predictions[name]
                results[name] = float(
                    np.mean(np.maximum(level * errors, (level - 1) * errors))
                )
            lower = sample_predictions["P10"]
            upper = sample_predictions["P90"]
            results["coverage"] = float(
                np.mean((sample_actuals >= lower) & (sample_actuals <= upper)) * 100
            )
            results["width"] = float(np.mean(upper - lower))
            return results

        point_values = measure(np.arange(actuals.size))
        for _ in range(bootstrap_samples):
            selected_days = rng.integers(0, len(dates), size=len(dates))
            indices = np.concatenate(
                [indices_by_day[index] for index in selected_days]
            )
            sample_values = measure(indices)
            for name in bootstrap_values:
                bootstrap_values[name].append(sample_values[name])

        return {
            "p10PinballLossMW": _estimate(
                point_values["P10"], bootstrap_values["P10"]
            ),
            "p50PinballLossMW": _estimate(
                point_values["P50"], bootstrap_values["P50"]
            ),
            "p90PinballLossMW": _estimate(
                point_values["P90"], bootstrap_values["P90"]
            ),
            "intervalCoverage80Percent": _estimate(
                point_values["coverage"], bootstrap_values["coverage"]
            ),
            "meanIntervalWidthMW": _estimate(
                point_values["width"], bootstrap_values["width"]
            ),
            "quantileCrossingHoursCorrected": quantile_crossing_hours,
            "evaluatedHours": int(actuals.size),
            "correctionRule": (
                "P10, P50, and P90 predictions are sorted into ascending order per hour "
                "before scoring; crossingHours counts rows that required correction."
            ),
        }


def _is_leap_year(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _estimate(value: float, samples: Sequence[float]) -> Dict[str, float]:
    lower, upper = np.percentile(samples, BOOTSTRAP_CONFIDENCE_LEVELS)
    return {
        "value": float(value),
        "lower95": float(lower),
        "upper95": float(upper),
    }
