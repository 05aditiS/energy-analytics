"""Integration tests for FastAPI endpoints using TestClient."""

import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_root_endpoint():
    """Verify root health check endpoint returns 200."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["analysis_period"] == "2026-01"


def test_get_available_dates():
    """Verify /api/dates returns all 31 days of January 2026 in ascending order."""
    response = client.get("/api/dates")
    assert response.status_code == 200
    dates = response.json()
    assert len(dates) == 31
    assert dates[0] == "2026-01-01"
    assert dates[-1] == "2026-01-31"
    assert dates == sorted(dates)


def test_get_day_ahead_valid_date():
    """Verify /api/day-ahead returns exactly 48 settlement periods for a valid January date."""
    response = client.get("/api/day-ahead?date=2026-01-15")
    assert response.status_code == 200
    data = response.json()
    assert data["date"] == "2026-01-15"
    periods = data["settlementPeriods"]
    assert len(periods) == 48

    # Verify chronological ordering and valid period numbers
    for idx, p in enumerate(periods, start=1):
        assert p["settlementPeriod"] == idx
        assert "startTime" in p
        assert "actualMW" in p
        assert "actualPublishTime" in p
        assert "forecastMW" in p
        assert "differenceMW" in p
        assert "forecastPublishTime" in p


def test_get_hourly_day_ahead_returns_24_utc_hours():
    response = client.get("/api/day-ahead/hourly?date=2026-01-15")
    assert response.status_code == 200
    data = response.json()
    assert len(data["hourlyPeriods"]) == 24
    assert [period["hourUTC"] for period in data["hourlyPeriods"]] == list(range(24))


def test_get_day_ahead_invalid_date_format():
    """Verify /api/day-ahead rejects malformed date format with 400."""
    response = client.get("/api/day-ahead?date=15-01-2026")
    assert response.status_code == 400
    assert "Invalid date format" in response.json()["detail"]


def test_get_day_ahead_outside_january_2026():
    """Verify /api/day-ahead rejects dates outside January 2026 with 400."""
    response = client.get("/api/day-ahead?date=2026-02-01")
    assert response.status_code == 400
    assert "outside the analysis period" in response.json()["detail"]

    response2 = client.get("/api/day-ahead?date=2025-12-31")
    assert response2.status_code == 400
    assert "outside the analysis period" in response2.json()["detail"]


def test_get_metrics_summary():
    """Verify /api/metrics/summary returns valid summary metric schema."""
    response = client.get("/api/metrics/summary")
    assert response.status_code == 200
    data = response.json()
    for key in ["comparablePeriods", "missingActualPeriods", "missingForecastPeriods"]:
        assert key in data
        assert isinstance(data[key], int)


def test_get_hourly_metrics():
    """Verify /api/metrics/hourly returns exactly 24 UTC-hour profiles."""
    response = client.get("/api/metrics/hourly")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 24
    for hour, metric in enumerate(data):
        assert metric["hourUTC"] == hour
        assert "sampleCount" in metric
        assert "averageErrorMW" in metric
        assert "maeMW" in metric


def test_evaluation_benchmark_endpoint_returns_service_result(monkeypatch):
    from app import main

    expected = {
        "analysisStartDate": "2025-01-01",
        "analysisEndDate": "2025-12-31",
        "outOfFoldStartDate": "2025-03-02",
        "outOfFoldEndDate": "2025-12-31",
        "trainingScheme": "Expanding-window rolling origin, split by delivery day",
        "featureSet": "Five unweighted regional NWP samples",
        "cutoffRule": "D-1 11:00 UTC; selected WINDFOR publish time must be at or before cutoff",
        "nwpAvailabilityNote": "Conservative NWP availability estimate",
        "randomSeed": 42,
        "bootstrapSamples": 1000,
        "minimumTrainingDays": 60,
        "trainingWarmupHours": 1440,
        "testBlockDays": 14,
        "foldCount": 1,
        "evaluatedHours": 24,
        "evaluatedDays": 1,
        "excludedHours": 0,
        "folds": [],
        "models": [],
        "quantileEvaluation": {
            "p10PinballLossMW": {"value": 1.0, "lower95": 0.9, "upper95": 1.1},
            "p50PinballLossMW": {"value": 2.0, "lower95": 1.9, "upper95": 2.1},
            "p90PinballLossMW": {"value": 3.0, "lower95": 2.9, "upper95": 3.1},
            "intervalCoverage80Percent": {"value": 80.0, "lower95": 75.0, "upper95": 85.0},
            "meanIntervalWidthMW": {"value": 500.0, "lower95": 450.0, "upper95": 550.0},
            "quantileCrossingHoursCorrected": 0,
            "evaluatedHours": 24,
            "correctionRule": "Sorted",
        },
    }

    class StubEvaluationService:
        def benchmark(self):
            return expected

    monkeypatch.setattr(main, "evaluation_service", StubEvaluationService())
    response = client.get("/api/evaluation/benchmark")
    assert response.status_code == 200
    assert response.json() == expected


def test_get_data_quality():
    """Verify /api/data-quality returns valid pipeline quality statistics."""
    response = client.get("/api/data-quality")
    assert response.status_code == 200
    data = response.json()
    assert data["expectedDeliveryPeriods"] == 1488
    assert "actualRecords" in data
    assert "forecastRecordsLoaded" in data
    assert "alignedPeriods" in data


def test_copilot_explains_delivery_date_cutoff():
    response = client.post(
        "/api/copilot/chat",
        json={"question": "Explain the D-1 cutoff", "date": "2026-01-15"},
    )
    assert response.status_code == 200
    answer = response.json()["answer"]
    assert "2026-01-14 11:00 UTC" in answer
    assert "at or before that cutoff" in answer


def test_copilot_does_not_make_unsupported_dispatch_claims():
    response = client.post(
        "/api/copilot/chat",
        json={"question": "How should I hedge cashout risk?", "date": "2026-01-15"},
    )
    assert response.status_code == 200
    answer = response.json()["answer"]
    assert "does not estimate cashout prices" in answer
    assert "recommend dispatch" in answer
    assert "£" not in answer


def test_copilot_rejects_dates_outside_analysis_range():
    response = client.post(
        "/api/copilot/chat",
        json={"question": "Explain the cutoff", "date": "2025-12-31"},
    )
    assert response.status_code == 400
