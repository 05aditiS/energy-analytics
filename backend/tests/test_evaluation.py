import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.schemas import HourlyAlignedRecord
from app.services.alignment import compute_day_ahead_cutoff
from app.services.evaluation import EvaluationDataError, EvaluationService


REGIONS = ("south_west", "east_anglia", "irish_sea", "north_east", "scotland")


class FakeAligner:
    def __init__(self, records):
        self.records = records

    def get_all_hourly_aligned_periods(self):
        return self.records


def write_nwp_day(directory: Path, delivery_date: date, late_availability: bool = False):
    run_init = datetime.combine(
        delivery_date - timedelta(days=1), time.min, tzinfo=timezone.utc
    )
    cutoff = datetime.fromisoformat(
        compute_day_ahead_cutoff(delivery_date).replace("Z", "+00:00")
    )
    available_by = run_init + timedelta(hours=6)
    if late_availability:
        available_by = cutoff + timedelta(minutes=1)

    locations = []
    for region_index, region in enumerate(REGIONS):
        records = []
        for hour in range(24):
            valid_time = datetime.combine(
                delivery_date, time(hour=hour), tzinfo=timezone.utc
            )
            records.append(
                {
                    "valid_time_utc": valid_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "hour_utc": hour,
                    "lead_hours": 24 + hour,
                    "wind_speed_100m": 10 + region_index + hour / 24,
                    "wind_direction_100m": 180 + region_index * 10,
                    "temperature_2m": 8 + hour / 24,
                }
            )
        locations.append({"region": region, "records": records})

    document = {
        "source": "Open-Meteo Single Runs API",
        "model": "ecmwf_ifs",
        "delivery_date": delivery_date.isoformat(),
        "run_init_utc": run_init.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "conservative_available_by_utc": available_by.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cutoff_utc": cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "units": {
            "wind_speed_100m": "m/s",
            "wind_direction_100m": "degrees",
            "temperature_2m": "degrees_C",
        },
        "locations": locations,
    }
    (directory / f"nwp_{delivery_date.isoformat()}.json").write_text(
        json.dumps(document), encoding="utf-8"
    )


def make_aligned_records(start: date, day_count: int):
    records = []
    for day_offset in range(day_count):
        delivery_date = start + timedelta(days=day_offset)
        for hour in range(24):
            actual = 3000 + 50 * (hour % 6) + day_offset
            records.append(
                HourlyAlignedRecord(
                    hourUTC=hour,
                    startTime=f"{delivery_date.isoformat()}T{hour:02d}:00:00Z",
                    actualMW=float(actual),
                    actualPublishTime=(
                        f"{(delivery_date + timedelta(days=1)).isoformat()}T00:00:00Z"
                    ),
                    forecastMW=float(actual - 20 - day_offset % 3),
                    differenceMW=float(20 + day_offset % 3),
                    forecastPublishTime=(
                        f"{(delivery_date - timedelta(days=1)).isoformat()}T10:00:00Z"
                    ),
                )
            )
    return records


def test_benchmark_uses_expanding_day_splits_and_seeded_bootstrap(tmp_path: Path):
    start = date(2025, 1, 1)
    for offset in range(12):
        write_nwp_day(tmp_path, start + timedelta(days=offset))
    service = EvaluationService(
        aligner=FakeAligner(make_aligned_records(start, 12)),
        nwp_data_dir=tmp_path,
    )

    first = service.benchmark(
        minimum_training_days=8,
        test_block_days=2,
        bootstrap_samples=50,
        random_seed=17,
    )
    second = service.benchmark(
        minimum_training_days=8,
        test_block_days=2,
        bootstrap_samples=50,
        random_seed=17,
    )

    assert first == second
    assert first["foldCount"] == 2
    assert first["evaluatedHours"] == 4 * 24
    assert first["evaluatedDays"] == 4
    assert first["trainingWarmupHours"] == 7 * 24
    assert first["outOfFoldStartDate"] == "2025-01-09"
    assert first["outOfFoldEndDate"] == "2025-01-12"
    assert first["folds"][0]["trainDays"] == 7
    assert first["folds"][0]["trainEndDate"] < first["folds"][0]["testStartDate"]
    assert first["folds"][1]["trainEndDate"] < first["folds"][1]["testStartDate"]
    assert first["folds"][1]["trainDays"] > first["folds"][0]["trainDays"]
    assert [model["modelName"] for model in first["models"]] == [
        "Elexon WINDFOR",
        "WINDFOR + 7-day bias correction",
        "WINDFOR linear recalibration",
        "Linear regression",
        "LightGBM",
        "LightGBM weather + WINDFOR",
    ]
    models = {model["modelName"]: model for model in first["models"]}
    assert models["Elexon WINDFOR"]["skillScoreMAE"]["value"] == 0
    assert (
        models["WINDFOR linear recalibration"][
            "skillScoreMAEVsRecalibrated"
        ]["value"]
        == 0
    )
    for model in first["models"]:
        for field in (
            "skillScoreMAE",
            "skillScoreRMSE",
            "skillScoreMAEVsRecalibrated",
            "skillScoreRMSEVsRecalibrated",
        ):
            estimate = model[field]
            assert estimate["lower95"] <= estimate["upper95"]
    quantiles = first["quantileEvaluation"]
    assert quantiles["evaluatedHours"] == 4 * 24
    assert quantiles["p10PinballLossMW"]["value"] >= 0
    assert quantiles["p50PinballLossMW"]["value"] >= 0
    assert quantiles["p90PinballLossMW"]["value"] >= 0
    assert 0 <= quantiles["intervalCoverage80Percent"]["value"] <= 100
    assert quantiles["meanIntervalWidthMW"]["value"] >= 0
    assert 0 <= quantiles["quantileCrossingHoursCorrected"] <= 4 * 24


def test_trailing_windfor_bias_uses_only_delivery_days_d_minus_8_to_d_minus_2():
    delivery_date = date(2025, 2, 10)
    by_day = {}
    for offset in range(-9, 2):
        day = delivery_date + timedelta(days=offset)
        error = float(offset)
        by_day[day] = [
            SimpleNamespace(
                actual_mw=100 + error,
                elexon_forecast_mw=100.0,
                actual_publish_time=datetime.combine(
                    day + timedelta(days=1), time.min, tzinfo=timezone.utc
                ),
            )
        ]

    bias = EvaluationService._trailing_windfor_bias(by_day, delivery_date)
    assert bias == pytest.approx(sum(range(-8, -1)) / 7)

    for offset in (-1, 0, 1):
        day = delivery_date + timedelta(days=offset)
        by_day[day] = [
            SimpleNamespace(
                actual_mw=10000.0,
                elexon_forecast_mw=0.0,
                actual_publish_time=datetime.combine(
                    day + timedelta(days=1), time.min, tzinfo=timezone.utc
                ),
            )
        ]

    assert EvaluationService._trailing_windfor_bias(by_day, delivery_date) == bias


def test_trailing_windfor_bias_requires_all_seven_prior_days():
    delivery_date = date(2025, 2, 10)
    by_day = {
        delivery_date - timedelta(days=offset): [
            SimpleNamespace(
                actual_mw=100.0,
                elexon_forecast_mw=90.0,
                actual_publish_time=datetime.combine(
                    delivery_date - timedelta(days=offset - 1),
                    time.min,
                    tzinfo=timezone.utc,
                ),
            )
        ]
        for offset in range(2, 8)
    }

    with pytest.raises(EvaluationDataError, match="no available WINDFOR bias observations"):
        EvaluationService._trailing_windfor_bias(by_day, delivery_date)


def test_trailing_windfor_bias_excludes_actuals_published_after_decision_cutoff():
    delivery_date = date(2025, 2, 10)
    by_day = {}
    for offset in range(2, 9):
        day = delivery_date - timedelta(days=offset)
        by_day[day] = [
            SimpleNamespace(
                actual_mw=100.0,
                elexon_forecast_mw=90.0,
                actual_publish_time=datetime.combine(
                    day + timedelta(days=1), time.min, tzinfo=timezone.utc
                ),
            )
        ]
    latest_history_day = delivery_date - timedelta(days=2)
    by_day[latest_history_day] = [
        SimpleNamespace(
            actual_mw=100.0,
            elexon_forecast_mw=90.0,
            actual_publish_time=datetime.fromisoformat("2025-02-09T12:00:00+00:00"),
        )
    ]

    with pytest.raises(EvaluationDataError, match="no available WINDFOR bias observations"):
        EvaluationService._trailing_windfor_bias(by_day, delivery_date)


def test_benchmark_rejects_nwp_availability_after_cutoff(tmp_path: Path):
    delivery_date = date(2025, 1, 1)
    write_nwp_day(tmp_path, delivery_date, late_availability=True)
    service = EvaluationService(
        aligner=FakeAligner(make_aligned_records(delivery_date, 1)),
        nwp_data_dir=tmp_path,
    )

    with pytest.raises(EvaluationDataError, match="availability"):
        service.benchmark(
            minimum_training_days=1,
            test_block_days=1,
            bootstrap_samples=10,
        )


def test_benchmark_rejects_windfor_publish_after_cutoff(tmp_path: Path):
    delivery_date = date(2025, 1, 1)
    write_nwp_day(tmp_path, delivery_date)
    records = make_aligned_records(delivery_date, 1)
    records[0] = records[0].model_copy(
        update={"forecastPublishTime": "2024-12-31T11:00:01Z"}
    )
    service = EvaluationService(
        aligner=FakeAligner(records),
        nwp_data_dir=tmp_path,
    )

    with pytest.raises(EvaluationDataError, match="WINDFOR forecast published after cutoff"):
        service.benchmark(
            minimum_training_days=1,
            test_block_days=1,
            bootstrap_samples=10,
        )
