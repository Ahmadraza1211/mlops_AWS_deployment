"""
DAG 2: Scheduled Batch Inference and Monitoring Summary
=======================================================
Runs every 6 hours ("0 */6 * * *") independently of DAG 1 to:
1. Check that Champion model, metadata, and incoming_scoring.csv exist and pass schema checks.
2. Run batch inference with the active Champion model.
3. Fan-out in parallel to:
   - save_batch_predictions: write timestamped predictions CSV.
   - compute_monitoring_stats: write summary stats to artifacts/batch_stats.json.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import pandas as pd
from airflow.sdk import dag, task
from pendulum import datetime as pendulum_datetime

from include.ml.preprocess import FEATURE_COLUMNS, validate_dataframe

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
CHAMPION_MODEL_PATH = ARTIFACTS_DIR / "champion" / "model.joblib"
CHAMPION_METRICS_PATH = ARTIFACTS_DIR / "champion" / "metrics.json"
INCOMING_CSV_PATH = DATA_DIR / "incoming_scoring.csv"
STAGING_DIR = ARTIFACTS_DIR / "staging"
PREDICTIONS_DIR = ARTIFACTS_DIR / "predictions"
BATCH_STATS_PATH = ARTIFACTS_DIR / "batch_stats.json"


def _safe_run_id(run_id: str) -> str:
    """Make Airflow run_id safe for Windows/Linux filenames."""
    return run_id.replace(":", "-").replace("+", "_").replace("/", "_")


@dag(
    dag_id="batch_scoring_pipeline",
    schedule="0 */6 * * *",
    start_date=pendulum_datetime(2025, 1, 1, tz="UTC"),
    catchup=False,
    default_args={
        "owner": "propval",
        "retries": 2,
        "retry_delay": timedelta(seconds=15),
    },
    tags=["mlops", "batch-scoring", "milestone-1"],
)
def batch_scoring_pipeline():
    """Every-6-hours batch inference and monitoring stats DAG."""

    # Task 1: Pre-Flight Guard
    @task
    def check_inputs_and_model() -> dict:
        """Verify Champion artifacts and incoming_scoring.csv exist and pass validation."""
        for required_path in (CHAMPION_MODEL_PATH, CHAMPION_METRICS_PATH, INCOMING_CSV_PATH):
            if not required_path.exists():
                raise FileNotFoundError(f"Required input/artifact missing: {required_path}")

        metrics = json.loads(CHAMPION_METRICS_PATH.read_text(encoding="utf-8"))
        if "model_version" not in metrics:
            raise ValueError("metrics.json is missing 'model_version'.")

        df_incoming = pd.read_csv(INCOMING_CSV_PATH)
        validate_dataframe(df_incoming, require_target=False)

        print(
            f"Pre-flight check passed: Champion v{metrics['model_version']} | "
            f"{len(df_incoming):,} incoming rows validated."
        )
        return {
            "model_version": metrics["model_version"],
            "row_count": len(df_incoming),
        }

    # Task 2: Batch Inference
    @task
    def run_batch_inference(preflight_info: dict, **context) -> dict:
        """Load active Champion model, score incoming_scoring.csv, and stage output."""
        model = joblib.load(CHAMPION_MODEL_PATH)
        df_incoming = pd.read_csv(INCOMING_CSV_PATH)

        preds = model.predict(df_incoming[FEATURE_COLUMNS])
        df_scored = df_incoming.copy()
        df_scored["predicted_median_value"] = preds

        safe_id = _safe_run_id(context["run_id"])
        STAGING_DIR.mkdir(parents=True, exist_ok=True)
        staged_path = STAGING_DIR / f"staged_{safe_id}.csv"
        df_scored.to_csv(staged_path, index=False)

        print(
            f"Scored {len(df_scored):,} rows using Champion v{preflight_info['model_version']} "
            f"-> staged at {staged_path}"
        )
        return {
            "staged_path": str(staged_path),
            "safe_run_id": safe_id,
            "model_version": preflight_info["model_version"],
        }

    # Task 3A (Parallel Post-Processing): Save Timestamped Batch Predictions
    @task
    def save_batch_predictions(inference_info: dict) -> str:
        """Copy scored predictions to artifacts/predictions/batch_<run_id>.csv."""
        PREDICTIONS_DIR.mkdir(parents=True, exist_ok=True)
        dest_path = PREDICTIONS_DIR / f"batch_{inference_info['safe_run_id']}.csv"
        shutil.copyfile(inference_info["staged_path"], dest_path)

        print(f"Saved batch predictions to {dest_path}")
        return str(dest_path)

    # Task 3B (Parallel Post-Processing): Compute Monitoring Statistics
    @task
    def compute_monitoring_stats(inference_info: dict) -> dict:
        """Compute summary statistics and write artifacts/batch_stats.json."""
        df_scored = pd.read_csv(inference_info["staged_path"])
        preds = df_scored["predicted_median_value"]

        extreme_count = int(((preds < 0.5) | (preds > 5.0)).sum())
        stats = {
            "record_count": int(len(preds)),
            "mean_prediction": round(float(preds.mean()), 4),
            "min_prediction": round(float(preds.min()), 4),
            "max_prediction": round(float(preds.max()), 4),
            "extreme_prediction_count": extreme_count,
            "model_version": inference_info["model_version"],
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

        BATCH_STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
        BATCH_STATS_PATH.write_text(json.dumps(stats, indent=2), encoding="utf-8")

        print(f"Saved monitoring stats to {BATCH_STATS_PATH}: {stats}")
        return stats

    # Wire TaskFlow dependencies with fan-out post-processing
    preflight = check_inputs_and_model()
    inference = run_batch_inference(preflight)
    save_batch_predictions(inference)
    compute_monitoring_stats(inference)


batch_scoring_pipeline()
