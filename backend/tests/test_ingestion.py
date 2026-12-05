from pathlib import Path

from app.services.ingestion import IngestionService


def test_discover_files_uses_separate_actual_and_forecast_directories(tmp_path: Path):
    actual_dir = tmp_path / "actuals"
    forecast_dir = tmp_path / "forecasts"
    actual_dir.mkdir()
    forecast_dir.mkdir()

    actual_file = actual_dir / "fuelhh_2025-01-01_2025-01-07.json"
    ignored_forecast = actual_dir / "windfor_invalid_current_data.json"
    forecast_file = forecast_dir / "windfor_2024-12-31_2025-01-06.json"
    manifest = forecast_dir / "manifest_windfor.json"
    for path in (actual_file, ignored_forecast, forecast_file, manifest):
        path.write_text("{}", encoding="utf-8")

    actual_files, forecast_files = IngestionService(
        raw_data_dir=actual_dir,
        forecast_data_dir=forecast_dir,
    ).discover_files()

    assert actual_files == [actual_file]
    assert forecast_files == [forecast_file]
