"""
Automated Client Verification Script (client/test_client.py)
============================================================
Tests all six PropVal FastAPI endpoints against a target --base-url
(default: http://127.0.0.1:8000) and prints a pass/fail summary.
"""

from __future__ import annotations

import argparse
import sys
import time
from typing import Any, Dict, List, Tuple

import httpx

VALID_PAYLOADS: List[Dict[str, float]] = [
    {
        "MedInc": 8.3252,
        "HouseAge": 41.0,
        "AveRooms": 6.9841,
        "AveBedrms": 1.0238,
        "Population": 322.0,
        "AveOccup": 2.5556,
        "Latitude": 37.88,
        "Longitude": -122.23,
    },
    {
        "MedInc": 5.6431,
        "HouseAge": 52.0,
        "AveRooms": 5.8174,
        "AveBedrms": 1.0734,
        "Population": 558.0,
        "AveOccup": 2.5479,
        "Latitude": 37.85,
        "Longitude": -122.25,
    },
    {
        "MedInc": 3.8462,
        "HouseAge": 52.0,
        "AveRooms": 6.2819,
        "AveBedrms": 1.0811,
        "Population": 565.0,
        "AveOccup": 2.1815,
        "Latitude": 37.85,
        "Longitude": -122.25,
    },
]

INVALID_PAYLOAD: Dict[str, Any] = {
    "MedInc": -1.5,  # Invalid: must be > 0 -> expects HTTP 422
    "HouseAge": 20.0,
    "AveRooms": 5.0,
    "AveBedrms": 1.0,
    "Population": 500.0,
    "AveOccup": 2.5,
    "Latitude": 37.85,
    "Longitude": -122.25,
}


def run_check(
    client: httpx.Client,
    name: str,
    method: str,
    path: str,
    expected_status: int,
    json_body: Dict[str, Any] | None = None,
) -> Tuple[bool, int, float, str]:
    """Execute one HTTP request and verify the expected status code."""
    start = time.perf_counter()
    resp = client.request(method, path, json=json_body)
    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
    passed = resp.status_code == expected_status
    return passed, resp.status_code, latency_ms, resp.text[:120]


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify PropVal FastAPI endpoints.")
    parser.add_argument(
        "--base-url",
        type=str,
        default="http://127.0.0.1:8000",
        help="Target FastAPI base URL (default: http://127.0.0.1:8000)",
    )
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")

    checks = [
        ("GET /health", "GET", "/health", 200, None),
        ("GET /model/info", "GET", "/model/info", 200, None),
        ("POST /predict (valid #1)", "POST", "/predict", 200, VALID_PAYLOADS[0]),
        ("POST /predict (valid #2)", "POST", "/predict", 200, VALID_PAYLOADS[1]),
        ("POST /predict (valid #3)", "POST", "/predict", 200, VALID_PAYLOADS[2]),
        ("POST /predict (invalid 422)", "POST", "/predict", 422, INVALID_PAYLOAD),
        ("POST /predict/batch (3 rows)", "POST", "/predict/batch", 200, {"records": VALID_PAYLOADS}),
        ("GET /stats", "GET", "/stats", 200, None),
        ("POST /model/reload", "POST", "/model/reload", 200, None),
    ]

    print(f"Running PropVal API checks against: {base_url}\n")
    all_passed = True

    with httpx.Client(base_url=base_url, timeout=15.0) as client:
        for name, method, path, expected, body in checks:
            passed, status, latency, snippet = run_check(
                client, name, method, path, expected, body
            )
            tag = "PASS" if passed else "FAIL"
            if not passed:
                all_passed = False
            print(f"[{tag}] {name:<30} | HTTP {status} (expected {expected}) | {latency:>6.2f} ms")
            if not passed:
                print(f"       Response: {snippet}")

    print("\nSummary:", "ALL CHECKS PASSED" if all_passed else "SOME CHECKS FAILED")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
