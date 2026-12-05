"""Download Elexon FUELHH actuals and archived WINDFOR forecasts reproducibly.

The official Elexon Insights Solution dataset endpoint is public and requires no
API key. Requests are split into 7-day windows to stay conservative with API
response size and retryability. WINDFOR uses the stream endpoint because the
non-stream endpoint returns only the current forecast publication.
"""

import argparse
import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path


BASE_URL = "https://data.elexon.co.uk/bmrs/api/v1/datasets"
DATASETS = ("FUELHH", "WINDFOR")
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[1] / "data" / "validated_windfor_2025"


def inclusive_chunks(start: date, end: date, days: int):
    current = start
    while current <= end:
        chunk_end = min(current + timedelta(days=days - 1), end)
        yield current, chunk_end
        current = chunk_end + timedelta(days=1)


def build_request_url(dataset: str, start: date, end: date) -> str:
    if dataset == "FUELHH":
        endpoint = f"{BASE_URL}/{dataset}"
        params = urllib.parse.urlencode({
            "settlementDateFrom": start.isoformat(),
            "settlementDateTo": end.isoformat(),
            "format": "json",
        })
    else:
        endpoint = f"{BASE_URL}/{dataset}/stream"
        params = urllib.parse.urlencode({
            "publishDateTimeFrom": f"{start.isoformat()}T00:00:00Z",
            "publishDateTimeTo": f"{end.isoformat()}T23:59:59Z",
            "format": "json",
        })
    return f"{endpoint}?{params}"


def download_json(dataset: str, start: date, end: date, timeout: int) -> bytes:
    url = build_request_url(dataset, start, end)
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "energy-analytics-academic/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status} from {url}")
        return response.read()


def validate_response(dataset: str, payload: bytes) -> list:
    parsed = json.loads(payload.decode("utf-8"))
    if dataset == "WINDFOR" and isinstance(parsed, list):
        return parsed
    if isinstance(parsed, dict) and isinstance(parsed.get("data"), list):
        return parsed["data"]
    raise RuntimeError(f"Unexpected Elexon {dataset} response: expected a JSON data list")


def validate_range(dataset: str, rows: list, start: date, end: date) -> None:
    if not rows:
        raise RuntimeError(f"{dataset}: API returned no rows for {start} to {end}")
    for row in rows:
        if dataset == "FUELHH":
            row_date = date.fromisoformat(str(row.get("settlementDate", "")))
        else:
            row_date = date.fromisoformat(str(row.get("publishTime", ""))[:10])
        if not start <= row_date <= end:
            raise RuntimeError(
                f"{dataset}: API returned out-of-range row {row_date}; "
                f"requested {start} to {end}"
            )


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2025-01-01")
    parser.add_argument("--end", default="2025-12-31")
    parser.add_argument("--chunk-days", type=int, default=7)
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--delay", type=float, default=0.5)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--dataset", choices=("FUELHH", "WINDFOR", "both"), default="WINDFOR")
    args = parser.parse_args()

    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    if end < start:
        parser.error("end must not precede start")
    if args.chunk_days < 1:
        parser.error("chunk-days must be positive")

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    datasets = DATASETS if args.dataset == "both" else (args.dataset,)
    manifest = {
        "source": "Elexon Insights Solution API",
        "base_url": BASE_URL,
        "datasets": list(datasets),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "windfor_publish_start": (start - timedelta(days=1)).isoformat(),
        "windfor_publish_end": end.isoformat(),
        "chunk_days": args.chunk_days,
        "parameters": {
            "FUELHH": "settlementDateFrom/settlementDateTo (inclusive)",
            "WINDFOR": "publishDateTimeFrom/publishDateTimeTo on /stream (inclusive)",
            "format": "json",
        },
        "rate_limit_documentation": "No API key is documented; requests are intentionally delayed and split into 7-day chunks.",
        "files": [],
    }

    try:
        for dataset in datasets:
            dataset_start = start - timedelta(days=1) if dataset == "WINDFOR" else start
            for chunk_start, chunk_end in inclusive_chunks(dataset_start, end, args.chunk_days):
                filename = f"{dataset.lower()}_{chunk_start.isoformat()}_{chunk_end.isoformat()}.json"
                payload = download_json(dataset, chunk_start, chunk_end, args.timeout)
                rows = validate_response(dataset, payload)
                validate_range(dataset, rows, chunk_start, chunk_end)
                (output / filename).write_bytes(payload)
                manifest["files"].append({
                    "dataset": dataset,
                    "filename": filename,
                    "from": chunk_start.isoformat(),
                    "to": chunk_end.isoformat(),
                    "rows": len(rows),
                    "sha256": sha256(payload),
                    "bytes": len(payload),
                })
                print(f"downloaded {filename} ({len(payload)} bytes)")
                time.sleep(args.delay)
    except Exception as exc:
        print(f"download failed: {exc}", file=sys.stderr)
        return 1

    manifest_path = output / f"manifest_{start.isoformat()}_{end.isoformat()}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
