"""
PropVal Analytics — AWS Lambda Serverless Proxy (aws/lambda_function.py)
========================================================================
Uses ONLY Python's standard library (urllib.request, json, time, os, base64)
so no external dependency layer is required on Python 3.12 / 3.13 runtimes.

Environment variable:
    EC2_API_URL  — e.g. http://<EC2_PUBLIC_IP>:8000
"""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Dict

REQUIRED_FEATURES = (
    "MedInc",
    "HouseAge",
    "AveRooms",
    "AveBedrms",
    "Population",
    "AveOccup",
    "Latitude",
    "Longitude",
)


def _json_response(status_code: int, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Build a standard Lambda Function URL HTTP JSON response."""
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload),
    }


def _parse_event_body(event: Dict[str, Any]) -> Dict[str, Any]:
    """Extract and decode JSON body from a Lambda Function URL event or direct test."""
    if "body" not in event:
        return event

    raw_body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw_body = base64.b64decode(raw_body).decode("utf-8")

    if isinstance(raw_body, dict):
        return raw_body
    return json.loads(raw_body)


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Validate incoming 8 housing features and proxy POST /predict to EC2 FastAPI."""
    ec2_api_url = os.environ.get("EC2_API_URL", "").strip().rstrip("/")
    if not ec2_api_url:
        print("ERROR: EC2_API_URL environment variable is not set.")
        return _json_response(500, {"error": "EC2_API_URL environment variable is not configured."})

    # 1. Parse JSON body
    try:
        payload = _parse_event_body(event)
    except (ValueError, TypeError) as exc:
        print(f"STATUS=400 | Invalid JSON body: {exc}")
        return _json_response(400, {"error": f"Invalid JSON payload: {exc}"})

    # 2. Validate that all 8 required housing feature keys are present
    missing_keys = [key for key in REQUIRED_FEATURES if key not in payload]
    if missing_keys:
        msg = f"Missing required housing feature(s): {missing_keys}"
        print(f"STATUS=400 | {msg}")
        return _json_response(400, {"error": msg, "missing_features": missing_keys})

    # 3. Forward valid payload to <EC2_API_URL>/predict and measure round-trip latency
    target_url = f"{ec2_api_url}/predict"
    req = urllib.request.Request(
        url=target_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            ec2_status = resp.status
            ec2_body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        err_text = exc.read().decode("utf-8", errors="replace")
        print(f"STATUS={exc.code} | latency_ms={latency_ms} | upstream_error={err_text}")
        return _json_response(
            exc.code,
            {"error": "Upstream FastAPI returned an error", "details": err_text, "lambda_round_trip_ms": latency_ms},
        )
    except urllib.error.URLError as exc:
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        print(f"STATUS=502 | latency_ms={latency_ms} | connection_error={exc.reason}")
        return _json_response(
            502,
            {"error": f"Failed to reach EC2 FastAPI at {target_url}: {exc.reason}", "lambda_round_trip_ms": latency_ms},
        )

    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
    print(f"STATUS={ec2_status} | latency_ms={latency_ms} | target={target_url}")

    combined = {
        **ec2_body,
        "lambda_round_trip_ms": latency_ms,
        "proxied_via": "aws-lambda",
    }
    return _json_response(200, combined)
