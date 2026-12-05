"""Archive issue-time-aware ECMWF forecasts for the GB regional sample.

This uses Open-Meteo's Single Runs archive, not a reanalysis product. Each
delivery day uses the ECMWF IFS HRES 00 UTC run from the previous day.
"""

import argparse
import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import NWP_DATA_DIR
from app.services.alignment import compute_day_ahead_cutoff


ENDPOINT = "https://single-runs-api.open-meteo.com/v1/forecast"
SOURCE_DOCUMENTATION = "https://open-meteo.com/en/docs/single-runs-api"
MODEL_UPDATES_DOCUMENTATION = "https://open-meteo.com/en/docs/model-updates"
MODEL = "ecmwf_ifs"
HOURLY_VARIABLES = ("wind_speed_100m", "wind_direction_100m", "temperature_2m")
EXPECTED_UNITS = {
    "wind_speed_100m": "m/s",
    "wind_direction_100m": "°",
    "temperature_2m": "°C",
}
AVAILABILITY_DELAY_HOURS = 6
SAMPLE_POINTS = (
    {"region": "south_west", "latitude": 50.5, "longitude": -4.0},
    {"region": "east_anglia", "latitude": 52.5, "longitude": 1.5},
    {"region": "irish_sea", "latitude": 54.0, "longitude": -4.5},
    {"region": "north_east", "latitude": 55.5, "longitude": -1.5},
    {"region": "scotland", "latitude": 56.5, "longitude": -4.0},
)
DEFAULT_OUTPUT_DIR = NWP_DATA_DIR


def utc_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_window(delivery_date: date) -> tuple[datetime, datetime, datetime]:
    run_init = datetime.combine(
        delivery_date - timedelta(days=1),
        datetime_time.min,
        tzinfo=timezone.utc,
    )
    available_by = run_init + timedelta(hours=AVAILABILITY_DELAY_HOURS)
    cutoff = datetime.fromisoformat(
        compute_day_ahead_cutoff(delivery_date).replace("Z", "+00:00")
    )
    if cutoff.hour != 11 or cutoff.minute != 0:
        raise ValueError("NWP run validation requires the fixed D-1 11:00 UTC cutoff")
    validate_run_timing(run_init, available_by, cutoff)
    return run_init, available_by, cutoff


def validate_run_timing(
    run_init: datetime, available_by: datetime, cutoff: datetime
) -> None:
    if run_init.tzinfo is None or available_by.tzinfo is None or cutoff.tzinfo is None:
        raise ValueError("Run, availability, and cutoff timestamps must be timezone-aware")
    if run_init > cutoff:
        raise ValueError(f"Run initialized after the D-1 cutoff: {utc_iso(run_init)}")
    if available_by > cutoff:
        raise ValueError(
            f"Conservative availability time is after the D-1 cutoff: {utc_iso(available_by)}"
        )


def build_request_url(run_init: datetime) -> str:
    params = {
        "latitude": ",".join(str(point["latitude"]) for point in SAMPLE_POINTS),
        "longitude": ",".join(str(point["longitude"]) for point in SAMPLE_POINTS),
        "run": run_init.strftime("%Y-%m-%dT%H:%M"),
        "hourly": ",".join(HOURLY_VARIABLES),
        "models": MODEL,
        "forecast_days": "2",
        "timezone": "UTC",
        "wind_speed_unit": "ms",
    }
    return f"{ENDPOINT}?{urllib.parse.urlencode(params)}"


def download_json(url: str, timeout: int) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "energy-analytics-academic/1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status} from Open-Meteo Single Runs API")
        return response.read()


def parse_api_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def build_daily_document(payload: bytes, delivery_date: date) -> dict[str, Any]:
    parsed = json.loads(payload.decode("utf-8"))
    responses = parsed if isinstance(parsed, list) else [parsed]
    if len(responses) != len(SAMPLE_POINTS):
        raise RuntimeError(
            f"Expected {len(SAMPLE_POINTS)} location responses; received {len(responses)}"
        )

    run_init, available_by, cutoff = run_window(delivery_date)
    expected_times = {
        datetime.combine(
            delivery_date,
            datetime_time(hour=hour),
            tzinfo=timezone.utc,
        )
        for hour in range(24)
    }
    locations = []

    for point, response in zip(SAMPLE_POINTS, responses):
        if response.get("utc_offset_seconds") != 0:
            raise RuntimeError(f"{point['region']}: API response is not in UTC")
        hourly = response.get("hourly")
        units = response.get("hourly_units", {})
        if not isinstance(hourly, dict):
            raise RuntimeError(f"{point['region']}: response has no hourly data")
        for variable, expected_unit in EXPECTED_UNITS.items():
            if units.get(variable) != expected_unit:
                raise RuntimeError(
                    f"{point['region']}: unexpected {variable} unit {units.get(variable)!r}"
                )

        times = hourly.get("time", [])
        values = {name: hourly.get(name, []) for name in HOURLY_VARIABLES}
        if any(len(series) != len(times) for series in values.values()):
            raise RuntimeError(f"{point['region']}: hourly arrays have inconsistent lengths")

        indexed_values = {}
        for index, timestamp in enumerate(times):
            valid_time = parse_api_time(timestamp)
            if valid_time.date() == delivery_date:
                if valid_time in indexed_values:
                    raise RuntimeError(f"{point['region']}: duplicate UTC time {timestamp}")
                indexed_values[valid_time] = {
                    name: values[name][index] for name in HOURLY_VARIABLES
                }
        if set(indexed_values) != expected_times:
            raise RuntimeError(
                f"{point['region']}: expected 24 UTC hours for {delivery_date}, "
                f"received {len(indexed_values)}"
            )

        records = []
        for valid_time in sorted(expected_times):
            lead_hours = int((valid_time - run_init).total_seconds() // 3600)
            if not 24 <= lead_hours <= 47:
                raise RuntimeError(f"Unexpected forecast lead time: {lead_hours} hours")
            records.append({
                "valid_time_utc": utc_iso(valid_time),
                "hour_utc": valid_time.hour,
                "lead_hours": lead_hours,
                **indexed_values[valid_time],
            })

        locations.append({
            "region": point["region"],
            "requested_latitude": point["latitude"],
            "requested_longitude": point["longitude"],
            "grid_latitude": response.get("latitude"),
            "grid_longitude": response.get("longitude"),
            "elevation_m": response.get("elevation"),
            "records": records,
        })

    return {
        "source": "Open-Meteo Single Runs API",
        "source_documentation": SOURCE_DOCUMENTATION,
        "model_updates_documentation": MODEL_UPDATES_DOCUMENTATION,
        "endpoint": ENDPOINT,
        "model": MODEL,
        "delivery_date": delivery_date.isoformat(),
        "run_init_utc": utc_iso(run_init),
        "conservative_available_by_utc": utc_iso(available_by),
        "availability_basis": (
            "Open-Meteo documents 4-6 hours as typical distribution time for global "
            "models; run initialization plus 6 hours is used conservatively. "
            "Historical per-run API publication timestamps are not provided."
        ),
        "cutoff_utc": utc_iso(cutoff),
        "spatial_sampling": (
            "Five fixed regional sample points; unweighted and not capacity-weighted."
        ),
        "units": {
            "wind_speed_100m": "m/s",
            "wind_direction_100m": "degrees",
            "temperature_2m": "degrees_C",
        },
        "locations": locations,
    }


def validate_cached_document(document: dict[str, Any], delivery_date: date) -> None:
    run_init, available_by, cutoff = run_window(delivery_date)
    expected = {
        "source": "Open-Meteo Single Runs API",
        "model": MODEL,
        "delivery_date": delivery_date.isoformat(),
        "run_init_utc": utc_iso(run_init),
        "conservative_available_by_utc": utc_iso(available_by),
        "cutoff_utc": utc_iso(cutoff),
    }
    if any(document.get(key) != value for key, value in expected.items()):
        raise RuntimeError(f"Cached NWP document has unexpected metadata for {delivery_date}")
    locations = document.get("locations", [])
    if len(locations) != len(SAMPLE_POINTS) or any(
        len(location.get("records", [])) != 24 for location in locations
    ):
        raise RuntimeError(f"Cached NWP document is incomplete for {delivery_date}")


def manifest_metadata(start: date, end: date) -> dict[str, Any]:
    return {
        "source": "Open-Meteo Single Runs API",
        "source_documentation": SOURCE_DOCUMENTATION,
        "model_updates_documentation": MODEL_UPDATES_DOCUMENTATION,
        "endpoint": ENDPOINT,
        "model": MODEL,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "variables": list(HOURLY_VARIABLES),
        "wind_speed_unit": "m/s",
        "run_selection": "00:00 UTC on delivery date D-1",
        "availability_delay_hours": AVAILABILITY_DELAY_HOURS,
        "availability_basis": (
            "Conservative D-1 availability estimate is run initialization plus six hours; "
            "the archive does not expose historical API publication timestamps."
        ),
        "cutoff_rule": "D-1 11:00 UTC",
        "spatial_sampling": "Five fixed regional sample points; unweighted, not capacity-weighted",
        "locations": list(SAMPLE_POINTS),
    }


def write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    temporary_path.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download archived ECMWF IFS single runs with D-1 cutoff checks."
    )
    parser.add_argument("--start", default="2025-01-01")
    parser.add_argument("--end", default="2025-12-31")
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--delay", type=float, default=0.5)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_DIR))
    args = parser.parse_args()

    try:
        start = date.fromisoformat(args.start)
        end = date.fromisoformat(args.end)
    except ValueError as exc:
        parser.error(f"dates must use YYYY-MM-DD format: {exc}")
    if end < start:
        parser.error("end must not precede start")
    if args.timeout <= 0 or args.delay < 0:
        parser.error("timeout must be positive and delay cannot be negative")

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    manifest_path = output / f"manifest_nwp_{start.isoformat()}_{end.isoformat()}.json"
    expected_metadata = manifest_metadata(start, end)
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("metadata") != expected_metadata:
            legacy_metadata = {
                key: value
                for key, value in expected_metadata.items()
                if key not in {"source_documentation", "model_updates_documentation"}
            }
            if manifest.get("metadata") != legacy_metadata:
                raise RuntimeError(
                    f"Existing manifest does not match this request: {manifest_path}"
                )
            manifest["metadata"] = expected_metadata
            write_manifest(manifest_path, manifest)
    else:
        manifest = {"metadata": expected_metadata, "status": "in_progress", "files": []}
        write_manifest(manifest_path, manifest)

    manifest_entries = {entry["delivery_date"]: entry for entry in manifest["files"]}
    current = start
    downloaded_count = 0
    verified_count = 0
    try:
        while current <= end:
            filename = f"nwp_{current.isoformat()}.json"
            output_path = output / filename
            entry = manifest_entries.get(current.isoformat())
            downloaded_this_day = False
            if output_path.exists():
                if entry is None:
                    raise RuntimeError(
                        f"Refusing unmanifested existing file; preserved without overwrite: {output_path}"
                    )
                existing_bytes = output_path.read_bytes()
                if hashlib.sha256(existing_bytes).hexdigest() != entry["sha256"]:
                    raise RuntimeError(f"Checksum mismatch for cached file: {output_path}")
                cached_document = json.loads(existing_bytes.decode("utf-8"))
                validate_cached_document(cached_document, current)
                verified_count += 1
            else:
                if entry is not None:
                    raise RuntimeError(f"Manifested file is missing: {output_path}")
                run_init, _, _ = run_window(current)
                url = build_request_url(run_init)
                payload = download_json(url, args.timeout)
                document = build_daily_document(payload, current)
                encoded = (json.dumps(document, indent=2) + "\n").encode("utf-8")
                with output_path.open("xb") as output_file:
                    output_file.write(encoded)
                downloaded_this_day = True
                downloaded_count += 1
                entry = {
                    "delivery_date": current.isoformat(),
                    "filename": filename,
                    "rows": sum(len(location["records"]) for location in document["locations"]),
                    "run_init_utc": document["run_init_utc"],
                    "conservative_available_by_utc": document["conservative_available_by_utc"],
                    "cutoff_utc": document["cutoff_utc"],
                    "sha256": hashlib.sha256(encoded).hexdigest(),
                }
                manifest["files"].append(entry)
                manifest["files"].sort(key=lambda item: item["delivery_date"])
                manifest_entries[current.isoformat()] = entry
                write_manifest(manifest_path, manifest)
                print(f"downloaded {filename} ({entry['rows']} hourly location records)")

            current += timedelta(days=1)
            if downloaded_this_day and current <= end and args.delay:
                time.sleep(args.delay)

        manifest["status"] = "complete"
        write_manifest(manifest_path, manifest)
        print(
            f"complete: downloaded {downloaded_count}, verified {verified_count} existing days; "
            f"manifest={manifest_path}"
        )
        return 0
    except Exception as exc:
        print(f"NWP download failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
