import json
from datetime import date, datetime, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from scripts.download_open_meteo_runs import (
    HOURLY_VARIABLES,
    MODEL,
    SAMPLE_POINTS,
    build_daily_document,
    build_request_url,
    run_window,
    validate_run_timing,
)


def build_response_payload(delivery_date: date, include_last_hour: bool = True) -> bytes:
    hours = range(24 if include_last_hour else 23)
    timestamps = [
        f"{delivery_date.isoformat()}T{hour:02d}:00"
        for hour in hours
    ]
    responses = []
    for point in SAMPLE_POINTS:
        responses.append({
            "latitude": point["latitude"],
            "longitude": point["longitude"],
            "elevation": 10,
            "utc_offset_seconds": 0,
            "timezone": "GMT",
            "hourly_units": {
                "wind_speed_100m": "m/s",
                "wind_direction_100m": "°",
                "temperature_2m": "°C",
            },
            "hourly": {
                "time": timestamps,
                "wind_speed_100m": [8.0] * len(timestamps),
                "wind_direction_100m": [270] * len(timestamps),
                "temperature_2m": [5.0] * len(timestamps),
            },
        })
    return json.dumps(responses).encode("utf-8")


def test_single_run_request_is_pinned_to_archived_model_and_utc():
    run_init, _, _ = run_window(date(2025, 1, 15))

    params = parse_qs(urlparse(build_request_url(run_init)).query)

    assert params["run"] == ["2025-01-14T00:00"]
    assert params["models"] == [MODEL]
    assert params["timezone"] == ["UTC"]
    assert params["wind_speed_unit"] == ["ms"]
    assert params["hourly"] == [",".join(HOURLY_VARIABLES)]
    assert len(params["latitude"][0].split(",")) == len(SAMPLE_POINTS)


def test_archived_run_and_conservative_availability_precede_cutoff():
    run_init, available_by, cutoff = run_window(date(2025, 1, 1))

    assert run_init.isoformat() == "2024-12-31T00:00:00+00:00"
    assert available_by.isoformat() == "2024-12-31T06:00:00+00:00"
    assert cutoff.isoformat() == "2024-12-31T11:00:00+00:00"


def test_late_conservative_availability_is_rejected():
    run_init = datetime(2025, 1, 14, 6, tzinfo=timezone.utc)
    available_by = datetime(2025, 1, 14, 12, tzinfo=timezone.utc)
    cutoff = datetime(2025, 1, 14, 11, tzinfo=timezone.utc)

    with pytest.raises(ValueError, match="after the D-1 cutoff"):
        validate_run_timing(run_init, available_by, cutoff)


def test_daily_archive_preserves_issue_time_and_exact_delivery_hours():
    delivery_date = date(2025, 1, 1)

    document = build_daily_document(build_response_payload(delivery_date), delivery_date)

    assert document["run_init_utc"] == "2024-12-31T00:00:00Z"
    assert document["conservative_available_by_utc"] == "2024-12-31T06:00:00Z"
    assert document["cutoff_utc"] == "2024-12-31T11:00:00Z"
    assert len(document["locations"]) == len(SAMPLE_POINTS)
    for location in document["locations"]:
        assert len(location["records"]) == 24
        assert location["records"][0]["lead_hours"] == 24
        assert location["records"][-1]["lead_hours"] == 47
        assert location["records"][0]["wind_speed_100m"] == 8.0


def test_daily_archive_rejects_missing_delivery_hour():
    delivery_date = date(2025, 1, 1)

    with pytest.raises(RuntimeError, match="expected 24 UTC hours"):
        build_daily_document(
            build_response_payload(delivery_date, include_last_hour=False),
            delivery_date,
        )


def test_daily_archive_rejects_unexpected_variable_units():
    delivery_date = date(2025, 1, 1)
    parsed = json.loads(build_response_payload(delivery_date).decode("utf-8"))
    parsed[0]["hourly_units"]["wind_direction_100m"] = "radians"

    with pytest.raises(RuntimeError, match="unexpected wind_direction_100m unit"):
        build_daily_document(json.dumps(parsed).encode("utf-8"), delivery_date)
