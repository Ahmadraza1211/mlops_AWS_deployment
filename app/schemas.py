"""
Pydantic v2 request and response schemas for the PropVal FastAPI service.
Enforces exact California Housing feature names and realistic numeric bounds.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class HousingFeatures(BaseModel):
    """Single property valuation input matching the 8 California Housing features."""

    MedInc: float = Field(..., gt=0, description="Median income in block group (> 0)")
    HouseAge: float = Field(..., ge=0, description="Median house age in years (>= 0)")
    AveRooms: float = Field(..., gt=0, description="Average rooms per household (> 0)")
    AveBedrms: float = Field(..., gt=0, description="Average bedrooms per household (> 0)")
    Population: float = Field(..., gt=0, description="Block group population (> 0)")
    AveOccup: float = Field(..., gt=0, description="Average household occupancy (> 0)")
    Latitude: float = Field(..., ge=32.0, le=42.5, description="California latitude [32.0, 42.5]")
    Longitude: float = Field(..., ge=-125.0, le=-114.0, description="California longitude [-125.0, -114.0]")


class BatchPredictRequest(BaseModel):
    """Batch inference payload accepting between 1 and 50 property records."""

    records: List[HousingFeatures] = Field(..., min_length=1, max_length=50)


class PredictResponse(BaseModel):
    """Exact response contract for POST /predict."""

    predicted_median_value: float
    model_version: str
    latency_ms: float
    inference_source: str


class BatchPredictResponse(BaseModel):
    """Response contract for POST /predict/batch with summary statistics."""

    predictions: List[float]
    count: int
    mean: float
    min: float
    max: float
    model_version: str
    latency_ms: float
    inference_source: str


class HealthResponse(BaseModel):
    """Response contract for GET /health."""

    status: str
    model_loaded: bool
    model_version: str


class ModelInfoResponse(BaseModel):
    """Response contract for GET /model/info."""

    model_version: str
    model_family: str
    feature_names: List[str]
    rmse: float
    mae: float
    r2: float
    promoted_at: Optional[str] = None
    trained_at: Optional[str] = None


class StatsResponse(BaseModel):
    """Response contract for GET /stats."""

    total_predictions_served: int
    mean_latency_ms: float
    batch_stats: Optional[Dict[str, Any]] = None


class ReloadResponse(BaseModel):
    """Response contract for POST /model/reload."""

    status: str
    previous_model_version: str
    new_model_version: str
