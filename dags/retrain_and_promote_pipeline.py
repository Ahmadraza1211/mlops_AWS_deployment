"""
DAG 1: Automated Retraining and Champion-Challenger Promotion
=============================================================
Runs daily (@daily) to:
1. Merge baseline_train.csv and new_batch.csv and validate data quality.
2. Train Model A (RandomForestRegressor) and Model B (HistGradientBoostingRegressor) in parallel.
3. Evaluate both candidates on eval_holdout.csv and pass lightweight scores via XCom.
4. Branch (@task.branch): promote the best challenger if R^2 >= 0.78 and delta R^2 >= 0.005,
   otherwise keep the current Champion.
5. Run a final join task regardless of which branch was chosen.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from airflow.sdk import TriggerRule, dag, task
from pendulum import datetime as pendulum_datetime

from include.ml.evaluate import evaluate_model
from include.ml.preprocess import validate_dataframe
from include.ml.train import train_model

# Resolve project root so paths work both inside Astro Docker and locally
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
CHAMPION_DIR = ARTIFACTS_DIR / "champion"
CANDIDATES_DIR = ARTIFACTS_DIR / "candidates"
STAGING_DIR = ARTIFACTS_DIR / "staging"
ARCHIVE_DIR = ARTIFACTS_DIR / "archive"

MIN_PROMOTION_R2 = 0.78
MIN_R2_IMPROVEMENT = 0.005


def _bump_major_version(version_str: str) -> str:
    """Increment the major semantic version (e.g., '1.0.0' -> '2.0.0')."""
    try:
        major = int(version_str.split(".")[0])
        return f"{major + 1}.0.0"
    except (ValueError, IndexError):
        return "2.0.0"


@dag(
    dag_id="retrain_and_promote_pipeline",
    schedule="@daily",
    start_date=pendulum_datetime(2025, 1, 1, tz="UTC"),
    catchup=False,
    default_args={"owner": "propval", "retries": 2},
    tags=["mlops", "retraining", "milestone-1"],
)
def retrain_and_promote_pipeline():
    """Daily retraining, evaluation, and champion-challenger promotion DAG."""

    # Task 1: Data Ingestion & Validation
    @task
    def ingest_and_validate_data() -> str:
        """Merge baseline_train.csv and new_batch.csv, validate schema/bounds, and save."""
        baseline_df = pd.read_csv(DATA_DIR / "baseline_train.csv")
        new_batch_df = pd.read_csv(DATA_DIR / "new_batch.csv")

        merged_df = pd.concat([baseline_df, new_batch_df], ignore_index=True)
        validate_dataframe(merged_df, require_target=True)

        STAGING_DIR.mkdir(parents=True, exist_ok=True)
        merged_path = STAGING_DIR / "merged_train.csv"
        merged_df.to_csv(merged_path, index=False)

        print(f"Validated and saved {len(merged_df):,} combined rows to {merged_path}")
        return str(merged_path)

    # Task 2A: Parallel Candidate Training — Model A (RandomForestRegressor)
    @task
    def train_random_forest(train_csv_path: str) -> dict:
        """Train RandomForestRegressor pipeline on the combined dataset."""
        CANDIDATES_DIR.mkdir(parents=True, exist_ok=True)
        model_path = CANDIDATES_DIR / "random_forest.joblib"
        train_model(
            data_path=train_csv_path,
            output_path=model_path,
            model_name="random_forest",
            random_state=42,
        )
        return {
            "model_name": "random_forest",
            "model_family": "RandomForestRegressor",
            "model_path": str(model_path),
        }

    # Task 2B: Parallel Candidate Training — Model B (HistGradientBoostingRegressor)
    @task
    def train_hist_gb(train_csv_path: str) -> dict:
        """Train HistGradientBoostingRegressor pipeline on the combined dataset."""
        CANDIDATES_DIR.mkdir(parents=True, exist_ok=True)
        model_path = CANDIDATES_DIR / "hist_gb.joblib"
        train_model(
            data_path=train_csv_path,
            output_path=model_path,
            model_name="hist_gb",
            random_state=42,
        )
        return {
            "model_name": "hist_gb",
            "model_family": "HistGradientBoostingRegressor",
            "model_path": str(model_path),
        }

    # Task 3: Evaluation & XCom Metadata Passing
    @task
    def evaluate_candidates(rf_info: dict, hgb_info: dict) -> dict:
        """Evaluate both candidates on eval_holdout.csv and return lightweight scores."""
        eval_path = DATA_DIR / "eval_holdout.csv"
        results = {}

        for info in (rf_info, hgb_info):
            metrics = evaluate_model(
                model_path=info["model_path"],
                eval_path=eval_path,
                metrics_path=None,
                model_version="candidate",
                model_family=info["model_family"],
                random_state=42,
            )
            results[info["model_name"]] = {
                "model_family": info["model_family"],
                "model_path": info["model_path"],
                "rmse": metrics["rmse"],
                "mae": metrics["mae"],
                "r2": metrics["r2"],
                "eval_rows": metrics["eval_rows"],
            }

        return results

    # Task 4: Champion-vs-Challenger Branching
    @task.branch
    def select_champion_or_challenger(candidate_results: dict) -> str:
        """Compare best challenger against current Champion and choose branch."""
        metrics_file = CHAMPION_DIR / "metrics.json"
        current_metrics = json.loads(metrics_file.read_text(encoding="utf-8"))
        champion_r2 = float(current_metrics["r2"])
        champion_version = current_metrics["model_version"]

        # Pick the candidate with the highest R^2
        best_key = max(candidate_results, key=lambda k: candidate_results[k]["r2"])
        best = candidate_results[best_key]
        best_r2 = float(best["r2"])
        delta_r2 = best_r2 - champion_r2

        print(
            f"Champion v{champion_version} R2={champion_r2:.4f} | "
            f"Best Challenger ({best['model_family']}) R2={best_r2:.4f} | "
            f"Delta R2={delta_r2:.4f}"
        )

        if best_r2 >= MIN_PROMOTION_R2 and delta_r2 >= MIN_R2_IMPROVEMENT:
            print("Promotion criteria met -> branching to promote_challenger")
            return "promote_challenger"

        print("Promotion criteria NOT met -> branching to keep_current_champion")
        return "keep_current_champion"

    # Task 5A: Promote Winning Challenger
    @task
    def promote_challenger(candidate_results: dict) -> dict:
        """Archive current Champion, promote winning candidate, and update metrics.json."""
        metrics_file = CHAMPION_DIR / "metrics.json"
        model_file = CHAMPION_DIR / "model.joblib"

        old_metrics = json.loads(metrics_file.read_text(encoding="utf-8"))
        old_version = old_metrics["model_version"]

        # Archive existing champion
        version_archive = ARCHIVE_DIR / f"v{old_version}"
        version_archive.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(model_file, version_archive / "model.joblib")
        shutil.copyfile(metrics_file, version_archive / "metrics.json")
        print(f"Archived Champion v{old_version} to {version_archive}")

        # Promote winning candidate
        best_key = max(candidate_results, key=lambda k: candidate_results[k]["r2"])
        best = candidate_results[best_key]
        new_version = _bump_major_version(old_version)

        CHAMPION_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(best["model_path"], model_file)

        updated_metrics = evaluate_model(
            model_path=model_file,
            eval_path=DATA_DIR / "eval_holdout.csv",
            metrics_path=metrics_file,
            model_version=new_version,
            model_family=best["model_family"],
            random_state=42,
        )
        updated_metrics["promoted_at"] = datetime.now(timezone.utc).isoformat()
        metrics_file.write_text(json.dumps(updated_metrics, indent=2), encoding="utf-8")

        print(f"Promoted {best['model_family']} as Champion v{new_version}")
        return {"decision": "promoted", "new_version": new_version, "model": best["model_family"]}

    # Task 5B: Keep Current Champion
    @task
    def keep_current_champion(candidate_results: dict) -> dict:
        """Log comparison details without modifying artifacts/champion/."""
        metrics_file = CHAMPION_DIR / "metrics.json"
        current_metrics = json.loads(metrics_file.read_text(encoding="utf-8"))
        best_key = max(candidate_results, key=lambda k: candidate_results[k]["r2"])
        best = candidate_results[best_key]

        print(
            f"The current champion (v{current_metrics['model_version']}, "
            f"R2={current_metrics['r2']:.4f}) is still the best or challenger "
            f"({best['model_family']}, R2={best['r2']:.4f}) did not meet thresholds."
        )
        return {"decision": "kept_current", "version": current_metrics["model_version"]}

    # Task 6: Join Task (runs regardless of which branch was chosen)
    @task(trigger_rule=TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS)
    def log_pipeline_summary(candidate_results: dict) -> None:
        """Log final pipeline summary after either promote or keep branch."""
        metrics_file = CHAMPION_DIR / "metrics.json"
        active = json.loads(metrics_file.read_text(encoding="utf-8"))

        print("=== Retrain & Promote Pipeline Summary ===")
        for name, scores in candidate_results.items():
            print(
                f"  Candidate {name} ({scores['model_family']}): "
                f"RMSE={scores['rmse']:.4f}, MAE={scores['mae']:.4f}, R2={scores['r2']:.4f}"
            )
        print(
            f"  Active Champion: v{active['model_version']} ({active['model_family']}) "
            f"| R2={active['r2']:.4f}"
        )

    # Wire TaskFlow dependencies
    merged_csv = ingest_and_validate_data()
    rf_model = train_random_forest(merged_csv)
    hgb_model = train_hist_gb(merged_csv)
    scores = evaluate_candidates(rf_model, hgb_model)

    branch_choice = select_champion_or_challenger(scores)
    promote_task = promote_challenger(scores)
    keep_task = keep_current_champion(scores)
    summary_task = log_pipeline_summary(scores)

    branch_choice >> [promote_task, keep_task] >> summary_task


retrain_and_promote_pipeline()
