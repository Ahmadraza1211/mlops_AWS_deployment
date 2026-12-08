"""
PropVal Analytics — Amazon SageMaker AI Training & Inference Script
==================================================================
Trains the winning HistGradientBoostingRegressor Pipeline inside a SageMaker
Training Job (or SageMaker Notebook/Studio) and provides the four SageMaker
inference handler functions:
  - model_fn(model_dir)
  - input_fn(request_body, request_content_type)
  - predict_fn(input_data, model)
  - output_fn(prediction, response_content_type)
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

FEATURE_COLUMNS = [
    "MedInc",
    "HouseAge",
    "AveRooms",
    "AveBedrms",
    "Population",
    "AveOccup",
    "Latitude",
    "Longitude",
]
TARGET_COLUMN = "MedHouseVal"


def build_winning_pipeline(random_state: int = 42) -> Pipeline:
    """Build the winning preprocessing + HistGradientBoostingRegressor pipeline."""
    return Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            (
                "model",
                HistGradientBoostingRegressor(
                    max_iter=300,
                    learning_rate=0.06,
                    max_depth=10,
                    l2_regularization=0.1,
                    random_state=random_state,
                ),
            ),
        ]
    )


def train(train_dir: str | Path, model_dir: str | Path, random_state: int = 42) -> Path:
    """Load training CSV(s) from train_dir, fit pipeline, and save model.joblib."""
    train_path = Path(train_dir)
    csv_files = sorted(train_path.glob("*.csv"))
    if not csv_files:
        raise FileNotFoundError(f"No CSV files found in {train_path}")

    # Load baseline_train.csv and new_batch.csv if present, otherwise all CSVs in train_dir
    frames = []
    for f in csv_files:
        if f.name in ("eval_holdout.csv", "incoming_scoring.csv"):
            continue
        frames.append(pd.read_csv(f))
    if not frames:
        frames = [pd.read_csv(f) for f in csv_files]

    df = pd.concat(frames, ignore_index=True)
    X_train = df[FEATURE_COLUMNS]
    y_train = df[TARGET_COLUMN]

    pipeline = build_winning_pipeline(random_state=random_state)
    pipeline.fit(X_train, y_train)

    out_dir = Path(model_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    model_file = out_dir / "model.joblib"
    joblib.dump(pipeline, model_file)
    print(f"Trained HistGradientBoostingRegressor on {len(X_train):,} rows -> {model_file}")

    # Optional holdout evaluation if eval_holdout.csv is present in train_dir
    eval_file = train_path / "eval_holdout.csv"
    if eval_file.exists():
        df_eval = pd.read_csv(eval_file)
        preds = pipeline.predict(df_eval[FEATURE_COLUMNS])
        rmse = float(np.sqrt(mean_squared_error(df_eval[TARGET_COLUMN], preds)))
        mae = float(mean_absolute_error(df_eval[TARGET_COLUMN], preds))
        r2 = float(r2_score(df_eval[TARGET_COLUMN], preds))
        print(f"Holdout Eval -> RMSE: {rmse:.4f} | MAE: {mae:.4f} | R2: {r2:.4f}")

    return model_file


# ---------------------------------------------------------------------------
# SageMaker Inference Handlers
# ---------------------------------------------------------------------------

def model_fn(model_dir: str) -> Pipeline:
    """Load the serialized scikit-learn Pipeline from model_dir."""
    model_path = Path(model_dir) / "model.joblib"
    return joblib.load(model_path)


def input_fn(request_body: str | bytes, request_content_type: str = "application/json") -> pd.DataFrame:
    """Parse JSON payload into an ordered DataFrame of the 8 housing features."""
    if request_content_type != "application/json":
        raise ValueError(f"Unsupported content type: {request_content_type}")

    if isinstance(request_body, bytes):
        request_body = request_body.decode("utf-8")

    payload: Any = json.loads(request_body)
    if isinstance(payload, dict) and "instances" in payload:
        records = payload["instances"]
    elif isinstance(payload, dict):
        records = [payload]
    elif isinstance(payload, list):
        records = payload
    else:
        raise ValueError("Unsupported JSON payload structure.")

    if records and isinstance(records[0], dict):
        return pd.DataFrame(records)[FEATURE_COLUMNS]
    return pd.DataFrame(records, columns=FEATURE_COLUMNS)


def predict_fn(input_data: pd.DataFrame, model: Pipeline) -> np.ndarray:
    """Run inference using the loaded scikit-learn Pipeline."""
    return model.predict(input_data)


def output_fn(prediction: np.ndarray, response_content_type: str = "application/json") -> tuple[str, str]:
    """Serialize predictions as JSON."""
    if response_content_type != "application/json":
        raise ValueError(f"Unsupported accept type: {response_content_type}")
    body = json.dumps({"predictions": [round(float(p), 4) for p in prediction]})
    return body, "application/json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SageMaker training entry point.")
    parser.add_argument(
        "--train-dir",
        type=str,
        default=os.environ.get("SM_CHANNEL_TRAIN", "data"),
    )
    parser.add_argument(
        "--model-dir",
        type=str,
        default=os.environ.get("SM_MODEL_DIR", "/opt/ml/model"),
    )
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    train(train_dir=args.train_dir, model_dir=args.model_dir, random_state=args.seed)
