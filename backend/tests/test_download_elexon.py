from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from scripts.download_elexon_2025 import (
    build_request_url,
    validate_range,
    validate_response,
)


def test_windfor_download_uses_archived_stream_and_publish_window():
    url = build_request_url(
        "WINDFOR",
        date(2024, 12, 31),
        date(2025, 1, 6),
    )
    parsed = urlparse(url)
    params = parse_qs(parsed.query)

    assert parsed.path.endswith("/datasets/WINDFOR/stream")
    assert params["publishDateTimeFrom"] == ["2024-12-31T00:00:00Z"]
    assert params["publishDateTimeTo"] == ["2025-01-06T23:59:59Z"]


def test_validate_response_supports_elexon_dataset_and_stream_formats():
    fuel_rows = validate_response("FUELHH", b'{"data":[{"fuelType":"WIND"}]}')
    forecast_rows = validate_response("WINDFOR", b'[{"dataset":"WINDFOR"}]')

    assert fuel_rows == [{"fuelType": "WIND"}]
    assert forecast_rows == [{"dataset": "WINDFOR"}]


def test_validate_range_rejects_current_forecasts_for_historical_request():
    rows = [
        {
            "dataset": "WINDFOR",
            "publishTime": "2026-12-05T11:30:00Z",
            "startTime": "2026-12-04T21:00:00Z",
            "generation": 1000,
        }
    ]

    with pytest.raises(RuntimeError, match="out-of-range row"):
        validate_range("WINDFOR", rows, date(2025, 1, 1), date(2025, 1, 7))
