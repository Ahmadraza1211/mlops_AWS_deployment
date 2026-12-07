"""
PropVal Analytics — FastAPI Inference Service
=============================================
Serves the Airflow-promoted Champion model with:
- Lifespan model loading (fails fast if artifact is missing in local mode)
- Pydantic v2 input validation (HTTP 422 on invalid/out-of-range inputs)
- Asynchronous prediction audit logging via BackgroundTasks
- Live model reload without restarting Uvicorn (POST /model/reload)
- Optional SageMaker inference mode (INFERENCE_MODE=sagemaker) for Milestone 3
"""

from __future__ import annotations

import json
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import joblib
import pandas as pd
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException

from app.schemas import (
    BatchPredictRequest,
    BatchPredictResponse,
    HealthResponse,
    HousingFeatures,
    ModelInfoResponse,
    PredictResponse,
    ReloadResponse,
    StatsResponse,
)

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("propval-api")

# Configuration from environment variables
MODEL_PATH = Path(os.getenv("MODEL_PATH", "artifacts/champion/model.joblib"))
METADATA_PATH = Path(os.getenv("METADATA_PATH", "artifacts/champion/metrics.json"))
BATCH_STATS_PATH = Path(os.getenv("BATCH_STATS_PATH", "artifacts/batch_stats.json"))
PREDICTION_LOG_PATH = Path(os.getenv("PREDICTION_LOG_PATH", "artifacts/prediction_log.jsonl"))
INFERENCE_MODE = os.getenv("INFERENCE_MODE", "local").lower().strip()
SAGEMAKER_ENDPOINT_NAME = os.getenv("SAGEMAKER_ENDPOINT_NAME", "")
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")

FEATURE_ORDER = [
    "MedInc",
    "HouseAge",
    "AveRooms",
    "AveBedrms",
    "Population",
    "AveOccup",
    "Latitude",
    "Longitude",
]

# In-memory state managed across the server lifespan
app_state: Dict[str, Any] = {
    "model": None,
    "metadata": {},
    "total_predictions_served": 0,
    "latencies_ms": [],
    "sagemaker_client": None,
}


def _load_champion_from_disk() -> tuple[Any, Dict[str, Any]]:
    """Load champion model.joblib and metrics.json from disk, failing fast if missing."""
    if not MODEL_PATH.exists():
        logger.error("Champion model artifact not found at '%s'", MODEL_PATH)
        raise FileNotFoundError(f"Champion model artifact not found: {MODEL_PATH}")
    if not METADATA_PATH.exists():
        logger.error("Champion metadata not found at '%s'", METADATA_PATH)
        raise FileNotFoundError(f"Champion metadata not found: {METADATA_PATH}")

    model = joblib.load(MODEL_PATH)
    metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
    return model, metadata


def _append_audit_log(entry: Dict[str, Any]) -> None:
    """Append a single JSON line to the prediction audit log (runs in BackgroundTasks)."""
    PREDICTION_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with PREDICTION_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def _predict_rows(records: List[HousingFeatures]) -> tuple[List[float], str]:
    """Run inference using either the local joblib model or SageMaker endpoint."""
    rows = [r.model_dump() for r in records]

    if INFERENCE_MODE == "sagemaker":
        import boto3  # Imported only when sagemaker mode is active

        if app_state["sagemaker_client"] is None:
            app_state["sagemaker_client"] = boto3.client(
                "sagemaker-runtime", region_name=AWS_REGION
            )
        if not SAGEMAKER_ENDPOINT_NAME:
            raise HTTPException(
                status_code=500, detail="SAGEMAKER_ENDPOINT_NAME is not configured."
            )

        response = app_state["sagemaker_client"].invoke_endpoint(
            EndpointName=SAGEMAKER_ENDPOINT_NAME,
            ContentType="application/json",
            Body=json.dumps({"instances": rows}),
        )
        body = json.loads(response["Body"].read().decode("utf-8"))
        preds = [round(float(p), 4) for p in body["predictions"]]
        return preds, "sagemaker"

    df = pd.DataFrame(rows)[FEATURE_ORDER]
    raw_preds = app_state["model"].predict(df)
    preds = [round(float(p), 4) for p in raw_preds]
    return preds, "local"


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Load the Champion model once at startup and initialize serving metrics."""
    logger.info("Starting PropVal API in INFERENCE_MODE=%s", INFERENCE_MODE)
    model, metadata = _load_champion_from_disk()
    app_state["model"] = model
    app_state["metadata"] = metadata
    app_state["total_predictions_served"] = 0
    app_state["latencies_ms"] = []
    logger.info("Loaded Champion v%s (%s)", metadata.get("model_version"), metadata.get("model_family"))
    yield
    logger.info("Shutting down PropVal API.")


app = FastAPI(
    title="PropVal Analytics — Housing Valuation API",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Readiness check confirming the model is loaded in memory."""
    loaded = app_state["model"] is not None
    version = str(app_state["metadata"].get("model_version", "unknown"))
    return HealthResponse(status="ok", model_loaded=loaded, model_version=version)


@app.post("/predict", response_model=PredictResponse)
def predict(payload: HousingFeatures, background_tasks: BackgroundTasks) -> PredictResponse:
    """Predict median house value for a single property record."""
    start = time.perf_counter()
    preds, source = _predict_rows([payload])
    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

    version = str(app_state["metadata"].get("model_version", "unknown"))
    app_state["total_predictions_served"] += 1
    app_state["latencies_ms"].append(latency_ms)

    background_tasks.add_task(
        _append_audit_log,
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "endpoint": "/predict",
            "model_version": version,
            "latency_ms": latency_ms,
            "predicted_value": preds[0],
            "inference_source": source,
        },
    )
    return PredictResponse(
        predicted_median_value=preds[0],
        model_version=version,
        latency_ms=latency_ms,
        inference_source=source,
    )


@app.post("/predict/batch", response_model=BatchPredictResponse)
def predict_batch(
    payload: BatchPredictRequest, background_tasks: BackgroundTasks
) -> BatchPredictResponse:
    """Predict median house values for 1 to 50 property records."""
    start = time.perf_counter()
    preds, source = _predict_rows(payload.records)
    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

    version = str(app_state["metadata"].get("model_version", "unknown"))
    count = len(preds)
    app_state["total_predictions_served"] += count
    app_state["latencies_ms"].append(latency_ms)

    background_tasks.add_task(
        _append_audit_log,
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "endpoint": "/predict/batch",
            "model_version": version,
            "latency_ms": latency_ms,
            "batch_size": count,
            "inference_source": source,
        },
    )
    return BatchPredictResponse(
        predictions=preds,
        count=count,
        mean=round(sum(preds) / count, 4),
        min=round(min(preds), 4),
        max=round(max(preds), 4),
        model_version=version,
        latency_ms=latency_ms,
        inference_source=source,
    )


@app.get("/model/info", response_model=ModelInfoResponse)
def model_info() -> ModelInfoResponse:
    """Return active Champion metadata and held-out evaluation metrics."""
    meta = app_state["metadata"]
    return ModelInfoResponse(
        model_version=str(meta.get("model_version", "unknown")),
        model_family=str(meta.get("model_family", "unknown")),
        feature_names=list(meta.get("feature_names", FEATURE_ORDER)),
        rmse=float(meta.get("rmse", 0.0)),
        mae=float(meta.get("mae", 0.0)),
        r2=float(meta.get("r2", 0.0)),
        promoted_at=meta.get("promoted_at"),
        trained_at=meta.get("trained_at"),
    )


@app.get("/stats", response_model=StatsResponse)
def stats() -> StatsResponse:
    """Return live API serving metrics combined with latest Airflow batch stats."""
    latencies = app_state["latencies_ms"]
    mean_latency = round(sum(latencies) / len(latencies), 2) if latencies else 0.0

    batch_stats = None
    if BATCH_STATS_PATH.exists():
        batch_stats = json.loads(BATCH_STATS_PATH.read_text(encoding="utf-8"))

    return StatsResponse(
        total_predictions_served=app_state["total_predictions_served"],
        mean_latency_ms=mean_latency,
        batch_stats=batch_stats,
    )


@app.post("/model/reload", response_model=ReloadResponse)
def reload_model() -> ReloadResponse:
    """Hot-reload Champion model and metadata from disk without restarting Uvicorn."""
    prev_version = str(app_state["metadata"].get("model_version", "unknown"))
    model, metadata = _load_champion_from_disk()
    app_state["model"] = model
    app_state["metadata"] = metadata
    new_version = str(metadata.get("model_version", "unknown"))
    logger.info("Reloaded Champion model: v%s -> v%s", prev_version, new_version)
    return ReloadResponse(
        status="reloaded",
        previous_model_version=prev_version,
        new_model_version=new_version,
    )
