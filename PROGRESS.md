# PropVal Analytics — MLOps Assignment 03 Progress & Runbook

This document tracks everything completed across the assignment milestones, which starter files are used at each stage, what was configured or implemented, and exact commands to run and verify each component.

---

## Prerequisite Phase (Before Milestone 1) — **✅ Fully Completed (Local Pipeline + Astro Airflow UI)**

### 1. Usable Files from `mlops_a03_starter/`

All five files inside `mlops_a03_starter/mlops_a03_starter/` are directly usable before Milestone 1 (and serve as the foundation for Milestone 1):

| Starter File | Target Location | Role Before Milestone 1 | `# TODO` / Milestone Notes |
| :--- | :--- | :--- | :--- |
| `load_data.py` | `include/ml/load_data.py` | Fetches `fetch_california_housing` (20,640 rows) and splits it deterministically (`seed=42`) into 60% `baseline_train.csv`, 20% `new_batch.csv`, 10% `eval_holdout.csv`, and 10% `incoming_scoring.csv` (target removed). | Has an optional `# TODO` for summary logging during Airflow DAG integration. |
| `preprocess.py` | `include/ml/preprocess.py` | Provides `validate_dataframe()` (empty check, schema check, null check, numeric dtype check), `split_features_target()`, and `build_preprocessor()` (`SimpleImputer(strategy="median")` + `StandardScaler()`). | Has a `# TODO (Milestone 1 — Airflow Validation)` to add domain-range bounds (`MedInc > 0`, `Latitude` in `[32.0, 42.5]`, etc.). |
| `train.py` | `include/ml/train.py` | Builds and fits a `Pipeline(preprocessor, model)` for `ridge`, `random_forest`, or `hist_gb` and saves `model.joblib`. Used now to build **Champion v1.0 (`ridge`)**. | Has `# TODO`s for tuning `RandomForestRegressor` and `HistGradientBoostingRegressor` in Milestone 1. |
| `evaluate.py` | `include/ml/evaluate.py` | Loads `model.joblib`, scores `eval_holdout.csv`, computes `RMSE`, `MAE`, and `R²`, and writes `metrics.json`. Used now to record Champion v1.0 metadata. | Ready to reuse directly in Milestone 1 evaluation tasks. |
| `requirements.txt` | `requirements.txt` (merged) | Provides the pinned core ML dependencies (`numpy==2.1.3`, `pandas==2.2.3`, `scikit-learn==1.9.1`, `joblib==1.6.0`). | Extended later for Milestone 2 (FastAPI, Streamlit/Gradio) and Milestone 3 (`boto3`). |

> **Note:** `mlops_a03_starter/__MACOSX/` is a macOS archive metadata folder and is not used.

---

### 2. What Was Done

1. **Initialized Local Astro Airflow Project (`astro dev init --force`)**
   - Generated the Astro project skeleton in the repository root: `.astro/`, `dags/`, `include/`, `plugins/`, `tests/`, `Dockerfile` (`FROM astrocrpublic.azurecr.io/runtime:3.4-1`), `.dockerignore`, `.env`, `.gitignore`, `airflow_settings.yaml`, `packages.txt`, `README.md`, and `requirements.txt`.
2. **Set Up Repository Structure & Hygiene Files**
   - Created `include/ml/__init__.py` and copied `load_data.py`, `preprocess.py`, `train.py`, and `evaluate.py` into `include/ml/`.
   - Created `data/.gitkeep` and `artifacts/.gitkeep` so empty tracked directories persist in Git.
   - Created `.env.example` with all required service environment variables (`MODEL_PATH`, `METADATA_PATH`, `BATCH_STATS_PATH`, `PREDICTION_LOG_PATH`, `API_HOST`, `API_PORT`, `INFERENCE_MODE`, `SAGEMAKER_ENDPOINT_NAME`, `AWS_REGION`, `API_BASE_URL`).
   - Updated `.gitignore` to exclude `.env`, `*.pem`, `data/*.csv`, `artifacts/**/*.joblib`, `artifacts/**/*.csv`, `artifacts/**/*.json`, and `artifacts/**/*.jsonl` (while keeping `.gitkeep` files).
3. **Pinned ML Dependencies in `requirements.txt`**
   ```text
   numpy==2.4.4
   pandas==3.0.2
   scikit-learn==1.9.1
   joblib==1.6.0
   ```
   > **Why updated from `2.1.3` / `2.2.3`:** `astrocrpublic.azurecr.io/runtime:3.4-1` runs **Python 3.14.10**, which has no prebuilt Linux wheels for `pandas==2.2.3` / `numpy==2.1.3` (causing `pip` to fail compiling from source without `gcc`). Updating to `numpy==2.4.4` and `pandas==3.0.2` uses prebuilt `cp314` wheels and matches the local Python environment.
4. **Ran the Starter Pipeline Locally (Champion v1.0 Baseline)**
   - Partitioned the California Housing dataset into `data/` (`random_state=42`):
     - `data/baseline_train.csv`: `12,384` rows
     - `data/new_batch.csv`: `4,128` rows
     - `data/eval_holdout.csv`: `2,064` rows
     - `data/incoming_scoring.csv`: `2,064` rows (8 feature columns only)
   - Trained Ridge regression (`--model-name ridge`) on `data/baseline_train.csv` and saved to `artifacts/champion/model.joblib`.
   - Evaluated on `data/eval_holdout.csv` and saved `artifacts/champion/metrics.json`:
     ```json
     {
       "model_version": "1.0.0",
       "model_family": "Ridge",
       "eval_rows": 2064,
       "rmse": 0.7222,
       "mae": 0.5281,
       "r2": 0.6165,
       "random_state": 42
     }
     ```

---

### 3. How to Run and Verify

#### A. Re-run or Verify the Local Starter Pipeline
Run from the repository root (`Assignment03_MLOps/`):
```powershell
python include/ml/load_data.py --output-dir data --seed 42
python include/ml/train.py --data-path data/baseline_train.csv --model-name ridge --output-path artifacts/champion/model.joblib --seed 42
python include/ml/evaluate.py --model-path artifacts/champion/model.joblib --eval-path data/eval_holdout.csv --metrics-path artifacts/champion/metrics.json --model-version 1.0.0 --model-family Ridge --seed 42
```
**Expected checks:**
- `data/` contains the 4 CSV files with row counts `12,384 / 4,128 / 2,064 / 2,064`.
- `artifacts/champion/model.joblib` and `artifacts/champion/metrics.json` exist.
- `evaluate.py` prints `RMSE: 0.7222 | MAE: 0.5281 | R2: 0.6165`.

#### B. Start and Verify Local Astro Airflow Stack (Requires Docker Desktop)
> **Current Status: ✅ Verified (2026-12-05).** Airflow UI returns HTTP 200 at `http://localhost:8080`, `airflow dags list-import-errors` → `No data found` (zero import errors), and numpy 2.4.4 / pandas 3.0.2 / scikit-learn 1.9.1 / joblib 1.6.0 import and load the champion inside the scheduler container.
>
> **Troubleshooting log (why `astro dev start` hung for 1.5–2 h):**
> 1. **C: drive was full (0.1 GB free).** Docker stores images in `docker_data.vhdx` on C:. When the disk is full, BuildKit doesn't fail, it just stalls, and the Docker engine stops responding (`docker info` hangs). Fix: freed ~10 GB (npm/pip caches + Temp), restarted Docker Desktop. **Keep ≥ 10 GB free on C:.**
> 2. **The image built while the disk was full was corrupted.** 2,497 site-packages files were 0 bytes (`numpy.__version__` missing, `pip list` showed `None`). Fix: deleted the image + build cache, rebuilt with `astro dev start --no-cache`.
> 3. **PyPI timeout on slow internet** (`operation timed out`). This is a network issue, not code. Retrying fixed it.
> 4. An old Astro project (`airflow_547653`) restarted automatically and held ports 8080/5432. It's stopped now, with `--restart=no` set.
>
> **See build progress:** `$env:BUILDKIT_PROGRESS="plain"; astro dev start` prints every build step with timings. Docker shows no single % bar, but downloads show MB done / total.
>
> **`docker-compose.override.yml`** mounts `./data` and `./artifacts` into the Airflow containers, so DAG outputs (promoted champion, predictions, `batch_stats.json`) appear in the host folder for FastAPI.
>
> **Champion v1.0 was retrained with scikit-learn 1.9.1** (it had been trained with 1.9.0, which caused `InconsistentVersionWarning`). The metrics are unchanged: RMSE 0.7222 / MAE 0.5281 / R² 0.6165.

1. Launch **Docker Desktop** (WSL 2 backend) and wait until the Docker engine is running (`docker info` succeeds).
2. Start the local Airflow stack:
   ```powershell
   astro dev start
   ```
3. Open `http://localhost:8080` in your browser (default Astro credentials: `admin` / `admin`) and confirm:
   - Airflow UI loads cleanly.
   - Zero DAG import errors on the dashboard.

---

## Milestone 1: Workflow Orchestration (Apache Airflow + Astro) — **Code Complete (Ready to Run in Astro)**

### 1. What Was Implemented

1. **Domain-Range Validation (`include/ml/preprocess.py`)**
   - Completed the `# TODO (Milestone 1 — Airflow Validation)` inside `validate_dataframe()`:
     - `MedInc > 0`, `HouseAge >= 0`, `AveRooms > 0`, `Population > 0`, `Latitude` in `[32.0, 42.5]`, `Longitude` in `[-125.0, -114.0]`.
     - Raises `ValueError` with the column name and invalid row count if any record violates these bounds.

2. **Tuned Candidate Models (`include/ml/train.py`)**
   - **Model A (`RandomForestRegressor`):** `n_estimators=200, max_depth=20, min_samples_leaf=2, random_state=42, n_jobs=-1`
   - **Model B (`HistGradientBoostingRegressor`):** `max_iter=300, learning_rate=0.06, max_depth=10, l2_regularization=0.1, random_state=42`
   - **Verified Local Benchmark on `baseline_train.csv + new_batch.csv` (16,512 rows) evaluated on `eval_holdout.csv` (2,064 rows):**
     - Champion v1.0 (`Ridge`): `RMSE = 0.7222 | MAE = 0.5281 | R² = 0.6165`
     - Model A (`RandomForestRegressor`): `RMSE = 0.4955 | MAE = 0.3261 | R² = 0.8195`
     - Model B (`HistGradientBoostingRegressor`): `RMSE = 0.4517 | MAE = 0.3016 | R² = 0.8500`

3. **DAG 1 (`dags/retrain_and_promote_pipeline.py`) — Retraining & Champion-Challenger Promotion**
   - `@dag(schedule="@daily", catchup=False, default_args={"owner": "propval", "retries": 2})`
   - **Tasks:**
     1. `ingest_and_validate_data`: Merges `data/baseline_train.csv` + `data/new_batch.csv`, runs `validate_dataframe()`, saves `artifacts/staging/merged_train.csv`.
     2. `train_random_forest` & `train_hist_gb` (parallel): Train Model A and Model B into `artifacts/candidates/`.
     3. `evaluate_candidates`: Evaluates both on `data/eval_holdout.csv` and passes lightweight metric dicts via XCom.
     4. `select_champion_or_challenger` (`@task.branch`): Promotes only if `best_r2 >= 0.78` and `(best_r2 - champion_r2) >= 0.005`.
     5. `promote_challenger` (archives old Champion to `artifacts/archive/v1.0.0/`, promotes winner as `v2.0.0`) OR `keep_current_champion`.
     6. `log_pipeline_summary` (`TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS`): Join task that always logs the final summary.

4. **DAG 2 (`dags/batch_scoring_pipeline.py`) — Scheduled Batch Inference & Monitoring**
   - `@dag(schedule="0 */6 * * *", catchup=False, default_args={"owner": "propval", "retries": 2, "retry_delay": timedelta(seconds=15)})`
   - **Tasks:**
     1. `check_inputs_and_model`: Verifies `artifacts/champion/model.joblib`, `artifacts/champion/metrics.json`, and `data/incoming_scoring.csv` exist and pass `validate_dataframe(require_target=False)`.
     2. `run_batch_inference`: Scores `incoming_scoring.csv` with the active Champion model and stages the result.
     3. Parallel fan-out:
        - `save_batch_predictions`: Writes `artifacts/predictions/batch_<run_id>.csv`.
        - `compute_monitoring_stats`: Writes `record_count`, `mean_prediction`, `min_prediction`, `max_prediction`, `extreme_prediction_count` (`< 0.5` or `> 5.0`), `model_version`, and `generated_at` to `artifacts/batch_stats.json`.

---

### 2. How to Run, Test, and Capture Viva Screenshots

1. **Start Astro Airflow** (after ensuring Docker Desktop is healthy and has free disk space):
   > ⚠️ **Since Milestone 2, the root `Dockerfile` is the FastAPI image.** A plain `astro dev start` would build Airflow from the *FastAPI* Dockerfile. Always build Airflow from `Dockerfile.astro` and pass the image name:
   ```powershell
   docker build -f Dockerfile.astro -t propval-airflow:3.4-1 .
   astro dev start --image-name propval-airflow:3.4-1
   ```
   (Use `astro dev restart --image-name propval-airflow:3.4-1` to restart. `astro dev stop` works as usual.)
   Verify containers are up:
   ```powershell
   astro dev ps
   ```
   Open `http://localhost:8080` (login: `admin` / `admin`) and confirm **zero DAG import errors**.

2. **Run DAG 1 (`retrain_and_promote_pipeline`):**
   - In the Airflow UI, unpause and trigger **`retrain_and_promote_pipeline`**, or run via CLI:
     ```powershell
     astro dev run dags unpause retrain_and_promote_pipeline
     astro dev run dags trigger retrain_and_promote_pipeline
     ```
   - **Check outputs on disk:**
     ```powershell
     Get-Content artifacts/champion/metrics.json
     Get-ChildItem artifacts/archive/v1.0.0
     ```
     You should see Champion promoted to **`v2.0.0` (`HistGradientBoostingRegressor`, `R² = 0.8500`)** and `v1.0.0` archived in `artifacts/archive/v1.0.0/`.

3. **Run DAG 2 (`batch_scoring_pipeline`):**
   - Unpause and trigger **`batch_scoring_pipeline`**:
     ```powershell
     astro dev run dags unpause batch_scoring_pipeline
     astro dev run dags trigger batch_scoring_pipeline
     ```
   - **Check outputs on disk:**
     ```powershell
     Get-ChildItem artifacts/predictions
     Get-Content artifacts/batch_stats.json
     ```

4. **Failure & Retry Recovery Stress Test (for Screenshot (d)):**
   - Temporarily rename `data/incoming_scoring.csv`:
     ```powershell
     Rename-Item data/incoming_scoring.csv data/incoming_scoring.csv.bak
     ```
   - Trigger `batch_scoring_pipeline` in the Airflow UI and watch `check_inputs_and_model` fail and enter **`up_for_retry`** (it retries every 15 seconds, up to 2 retries).
   - Restore the file before/after retries complete:
     ```powershell
     Rename-Item data/incoming_scoring.csv.bak data/incoming_scoring.csv
     ```
   - If restored during retry, the next retry attempt succeeds automatically; otherwise trigger a clean recovery run and capture the logs.

5. **Screenshots Checklist for Report & Viva (PDF Page 8):**
   - **(a)** DAG 1 **Graph view** showing parallel training (`train_random_forest`, `train_hist_gb`), `@task.branch` routing, and `log_pipeline_summary` join task.
   - **(b)** DAG 1 **Grid/Run view** and **XCom** values from `evaluate_candidates`.
   - **(c)** DAG 2 **Graph view** showing fan-out post-processing (`save_batch_predictions` and `compute_monitoring_stats`).
   - **(d)** DAG 2 **failure/retry logs** (`FileNotFoundError`) followed by a **successful recovery run**.

## Milestone 2: FastAPI Local Serving & Slim Frontend — **Code Complete & Local API Verified** (screenshots + README pending)

### 1. What Was Implemented & Updated

1. **FastAPI Schemas & Service (`app/schemas.py`, `app/main.py`)**
   - **`app/schemas.py`:** Pydantic v2 validation for all 8 California Housing features (`MedInc > 0`, `HouseAge >= 0`, `AveRooms > 0`, `AveBedrms > 0`, `Population > 0`, `AveOccup > 0`, `Latitude` in `[32.0, 42.5]`, `Longitude` in `[-125.0, -114.0]`) and batch limit `1..50` records.
   - **`app/main.py`:**
     - `lifespan` loads `artifacts/champion/model.joblib` and `artifacts/champion/metrics.json` at startup (fails fast if missing).
     - `BackgroundTasks` appends JSON lines to `artifacts/prediction_log.jsonl`.
     - All 6 required endpoints: `GET /health`, `POST /predict`, `POST /predict/batch`, `GET /model/info`, `GET /stats`, `POST /model/reload`.
     - Supports `INFERENCE_MODE=local` (default) and `INFERENCE_MODE=sagemaker` (for Milestone 3).

2. **Slim Frontend (`frontend/app.py`)**
   - Single-page **Streamlit** app calling `API_BASE_URL` (`http://127.0.0.1:8000`) strictly via `httpx` (never imports `joblib`).
   - Includes 8 feature inputs + **Predict** button, **Model & Batch Stats Card**, and **Reload Champion Model** button.

3. **Automated Test Client (`client/test_client.py`)**
   - Verified all 9 checks against `http://127.0.0.1:8000`: **ALL CHECKS PASSED** (`GET /health`, `GET /model/info`, 3 valid `POST /predict`, 1 invalid `POST /predict` asserting `422`, `POST /predict/batch`, `GET /stats`, `POST /model/reload`).

4. **Updated Files (with comments noting previous state):**
   - `requirements.txt`: Added pinned Milestone 2 packages below the Milestone 1 ML pins. **Fixed (see 1.5):** FastAPI stack re-pinned to `fastapi==0.162.2`, `starlette==1.10.0`, `pydantic==2.14.3`, `uvicorn==0.54.0` (+ `python-dotenv==1.2.4`, `httpx==0.28.1`). `streamlit==1.68.0` moved to `frontend/requirements.txt`.
   - `Dockerfile`: Replaced Astro Airflow Dockerfile (backed up to `Dockerfile.astro`) with a lean, non-root `python:3.12.3-slim` FastAPI container running `uvicorn app.main:app --host 0.0.0.0 --port 8000` as `appuser`.
   - `Dockerfile.astro`: Airflow image. Built with `docker build -f Dockerfile.astro -t propval-airflow:3.4-1 .` and started with `astro dev start --image-name propval-airflow:3.4-1`.
   - `.dockerignore`: Extended Astro's `.dockerignore` to exclude `dags/`, `data/`, `frontend/`, `client/`, `aws/`, `artifacts/candidates/`, `artifacts/staging/`, `artifacts/archive/`, `artifacts/predictions/`, etc.

5. **Fixes Applied After First Local Run (2026-12-05)**

   | Issue | Cause | Fix |
   | :--- | :--- | :--- |
   | Browser shows `ERR_ADDRESS_INVALID` at `http://0.0.0.0:8000` (also `:8001`) | `0.0.0.0` is a **bind address** ("listen on every network card"), not a destination. Chrome refuses to open it. The server was running fine the whole time (`/health` → `{"status":"ok","model_loaded":true,"model_version":"5.0.0"}`). | Browse to **`http://127.0.0.1:8000/docs`** (or `http://localhost:8000/docs`). Keep `--host 0.0.0.0` in the uvicorn command, because Docker/EC2 need it. |
   | Root `Dockerfile` now builds FastAPI, so `astro dev start` would build Airflow from the wrong image | Astro always builds `./Dockerfile` | Airflow is now built from `Dockerfile.astro` + `astro dev start --image-name ...` (see Milestone 1, step 1) |
   | `requirements.txt` pinned `fastapi==0.141.1 / pydantic==2.11.7 / uvicorn==0.52.1` | Astro Runtime 3.4-1 ships `fastapi 0.162.2 / pydantic 2.14.3 / uvicorn 0.54.0` (Airflow 3's API server is FastAPI). The old pins would **downgrade Airflow's web stack**, and `pydantic 2.11.7` has no Python 3.14 wheel, so the build fails exactly like the numpy issue. | Re-pinned to the runtime's versions. One `requirements.txt` now works for Airflow, the API container and local dev. |
   | `streamlit` (+ pyarrow etc.) was installed into the Airflow and API images | Shared `requirements.txt` | Moved to `frontend/requirements.txt` (frontend runs only on the laptop). |
   | C: drive at ~3.7 GB free | Docker images + Airflow image | Keep **≥ 10 GB free** before any `docker build`; otherwise builds freeze/corrupt (see Prerequisite troubleshooting log). |

---

### 2. Step-by-Step: Run, Check, and Capture Milestone 2 Screenshots

> **Golden rule for URLs:** the server **listens** on `0.0.0.0`, and you **browse** to `127.0.0.1` (or `localhost`).
> | Service | Start command binds to | Open in browser |
> | :--- | :--- | :--- |
> | FastAPI | `--host 0.0.0.0 --port 8000` | `http://127.0.0.1:8000/docs` |
> | Streamlit | `--server.port 8501` | `http://localhost:8501` |
> | Airflow | Astro | `http://localhost:8080` |

#### Step 0 — One-time setup and pre-checks (any terminal, repo root)
```powershell
pip install -r requirements.txt -r frontend/requirements.txt
python -c "import fastapi,pydantic,uvicorn,sklearn;print(fastapi.__version__, pydantic.VERSION, uvicorn.__version__, sklearn.__version__)"
# expected: 0.162.2 2.14.3 0.54.0 1.9.1

Get-Content artifacts/champion/metrics.json      # champion must exist (model_version 5.0.0, HistGradientBoostingRegressor)
Test-Path artifacts/champion/model.joblib         # True
Test-Path artifacts/batch_stats.json              # True (written by DAG 2; needed for /stats batch summary)

netstat -ano | findstr ":8000 :8501"              # should be EMPTY. If a LISTENING line shows, a server is already running:
#   Stop-Process -Id <PID shown in last column>
```
**Check:** versions match, the files exist, and ports 8000 and 8501 are free. A `WinError 10048` ("only one usage of each socket address") means the port is taken. Stop the old process; changing the port doesn't fix this.

#### Step 1 — Terminal 1: start FastAPI → Screenshot (a)
```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
**Check in the terminal:**
- `Starting PropVal API in INFERENCE_MODE=local`
- `Loaded Champion v5.0.0 (HistGradientBoostingRegressor)`
- `Uvicorn running on http://0.0.0.0:8000` (this only means "listening on all interfaces". **Do not click it**)

**Check in the browser:** `http://127.0.0.1:8000/health` → `{"status":"ok","model_loaded":true,"model_version":"5.0.0"}`
then `http://127.0.0.1:8000/docs` → Swagger lists all **6** endpoints. Expand `POST /predict` → *Try it out* → paste the sample payload below → *Execute* → 200.

Sample payload (from the assignment's generator command):
```json
{"MedInc": 8.3252, "HouseAge": 41.0, "AveRooms": 6.984126984126984, "AveBedrms": 1.0238095238095237, "Population": 322.0, "AveOccup": 2.5555555555555554, "Latitude": 37.88, "Longitude": -122.23}
```
📸 **(a)** Terminal with uvicorn logs **and** Swagger `/docs` side by side.

#### Step 2 — Terminal 2: start Streamlit → Screenshot (b), 4 manual tests
Keep Terminal 1 running.
```powershell
streamlit run frontend/app.py --server.port 8501
```
Open `http://localhost:8501`. The caption must show `Connected to FastAPI backend: http://127.0.0.1:8000`.

| Test | Action | Expected result | Also check in Terminal 1 |
| :--- | :--- | :--- | :--- |
| b1 Valid | Default values → **Predict** | Value ≈ 4.x (×$100k), `model_version 5.0.0`, `latency_ms` | `POST /predict HTTP/1.1" 200` |
| b2 Invalid | `MedInc = -1` (or `Latitude = 50`) → **Predict** | Clean red **422** message naming the field (no Python traceback) | `POST /predict HTTP/1.1" 422` |
| b3 Stats | Predict 2–3 more times → **Refresh Stats** | `total_predictions_served` goes up; batch card shows `record_count 2064`, `model_version`, `generated_at` from DAG 2 | `GET /stats ... 200` |
| b4 Reload | **Reload Champion Model** | `previous 5.0.0 → new 5.0.0`, status `reloaded` | `Reloaded Champion model: v5.0.0 -> v5.0.0` |

📸 **(b)** One screenshot per test (4 total), with the uvicorn terminal visible if possible.

> **Optional, stronger evidence for the live reload (assignment Task 3 "Live Model Reload"):** while uvicorn keeps running, trigger DAG 1 again in Airflow (or copy an archived model back into `artifacts/champion/`), click **Reload** → the version change shows `previous X → new Y`, and `/model/info` updates **without restarting uvicorn**.

#### Step 3 — Terminal 3: automated client → Screenshot (c) + Table 2
Keep Terminal 1 running.
```powershell
python client/test_client.py --base-url http://127.0.0.1:8000
```
**Check:** 9 `[PASS]` lines → `ALL CHECKS PASSED`. Copy each status code + latency into **Table 2** of the report.
Also confirm the async audit log grew:
```powershell
Get-Content artifacts/prediction_log.jsonl -Tail 3
```
📸 **(c)** The command plus full output in one screenshot.

#### Step 4 — Docker container → Screenshot (d)
1. **Stop local uvicorn first** (Ctrl+C in Terminal 1), because the container also needs port 8000.
2. Check free disk space (needs ~1 GB; keep ≥ 10 GB free overall):
   ```powershell
   "{0:N1} GB free" -f ((Get-PSDrive C).Free/1GB)
   ```
3. Build and run (the root `Dockerfile` = FastAPI):
   ```powershell
   $env:BUILDKIT_PROGRESS="plain"
   docker build -t propval-api:1.0 .
   docker run --rm -p 8000:8000 --name propval-api-test propval-api:1.0
   ```
4. In a second terminal:
   ```powershell
   docker ps                                            # propval-api-test Up, 0.0.0.0:8000->8000/tcp
   docker exec propval-api-test whoami                  # appuser  (proves non-root)
   Invoke-RestMethod http://127.0.0.1:8000/health
   $body = '{"MedInc": 8.3252, "HouseAge": 41.0, "AveRooms": 6.984126984126984, "AveBedrms": 1.0238095238095237, "Population": 322.0, "AveOccup": 2.5555555555555554, "Latitude": 37.88, "Longitude": -122.23}'
   Invoke-RestMethod -Uri http://127.0.0.1:8000/predict -Method Post -ContentType "application/json" -Body $body
   python client/test_client.py --base-url http://127.0.0.1:8000   # optional: the full suite against the container
   ```
   **Expected:** `predicted_median_value`, `model_version: 5.0.0`, `latency_ms`, `inference_source: local`.
📸 **(d)** `docker ps` + the `/predict` response (+ container logs).
5. Stop it: `docker stop propval-api-test`.

#### Troubleshooting quick table
| Symptom | Meaning | Fix |
| :--- | :--- | :--- |
| `ERR_ADDRESS_INVALID` at `0.0.0.0:xxxx` | Browsing to a bind address | Use `127.0.0.1:xxxx` |
| `ERR_CONNECTION_REFUSED` at `127.0.0.1:8000` | Server not running / crashed | Look at Terminal 1 for a traceback; restart uvicorn |
| `[WinError 10048]` on start | Port already in use | `netstat -ano \| findstr :8000` → `Stop-Process -Id <PID>` |
| uvicorn exits with `FileNotFoundError: Champion model artifact not found` | Fail-fast lifespan (by design) | Run from repo root; run DAG 1 / the starter pipeline first |
| Streamlit shows "Could not reach FastAPI backend" | API down or wrong `API_BASE_URL` | Start uvicorn; `API_BASE_URL=http://127.0.0.1:8000` |
| `docker build` stuck for a long time | Disk full or slow PyPI | Check free space on C:, run with `BUILDKIT_PROGRESS=plain`, retry |
| `/stats` shows `batch_stats: null` | DAG 2 hasn't run yet | Trigger `batch_scoring_pipeline` in Airflow |

### 3. Remaining To-Dos Before Submitting Milestone 2
- [x] Screenshots (a)–(d) captured (2026-12-05) → `screenshots/milestone2/` (16 files). See `screenshots/milestone2/INDEX.md` for what each shows + **Table 2 filled in**. Crop the public-IP line in `b0_streamlit_terminal.png` before submitting.
- [x] Local uvicorn, Streamlit (4 manual tests), test client (9/9 PASS), and Docker container (`propval-api:1.0`, non-root `appuser`, 9/9 PASS) all verified with the aligned dependency pins.
- [x] **`README.md` rewritten** with exact commands: starter kit, Astro (`Dockerfile.astro` + `--image-name`), FastAPI, Streamlit, test client, Docker. AWS section is a placeholder for Milestone 3.
- [ ] Optional stronger live-reload evidence: change the champion on disk (DAG 1 promotion) while uvicorn runs, then Reload → `previous X → new Y`.
- [ ] Remove or ignore `dags/exampledag.py` (Astro sample DAG) so the Airflow UI shows only your two DAGs.
- [ ] Commit Milestone 2 (the assignment asks for at least one meaningful commit per milestone). Check `git status` first: no `.env`, CSVs or `.joblib` files.

## Milestone 3: Cloud Deployment (AWS Free Tier) — *Pending*
- [ ] Implement `aws/sagemaker_train.py` and deploy Serverless Inference Endpoint.
- [ ] Deploy containerized FastAPI to EC2 (`t3.micro`).
- [ ] Implement `aws/lambda_function.py` + Function URL proxy, then tear down all AWS resources.
