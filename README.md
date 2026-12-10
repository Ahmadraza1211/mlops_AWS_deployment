# PropVal Analytics — End-to-End MLOps Pipeline (Assignment 03)

Automated residential valuation for California census block groups
(`sklearn.datasets.fetch_california_housing`, target `MedHouseVal` in $100k).

| Layer | Tech | What it does |
| :--- | :--- | :--- |
| Milestone 1 — Orchestration | Apache Airflow 3 on Astro (`runtime:3.4-1`) | `retrain_and_promote_pipeline` (daily champion-challenger) + `batch_scoring_pipeline` (every 6 h) |
| Milestone 2 — Serving | FastAPI + Streamlit + Docker | 6-endpoint inference API, slim web card, automated client, non-root container |
| Milestone 3 — Cloud | SageMaker AI + EC2 + Lambda | Serverless inference, containerized API, validation proxy |

All splits and models use `random_state=42`.

---

## 0. Prerequisites

- Windows 11 + **Docker Desktop (WSL 2 backend)**, or Docker Engine on Linux
- **Astro CLI** (`astro version` ≥ 1.47)
- **Python 3.12** (local scripts, FastAPI, Streamlit)
- **≥ 10 GB free disk** on the drive that holds Docker's data. If the disk is nearly full, Docker builds hang silently or produce corrupted images.

```powershell
git clone <this-repo-url> propval-mlops-a03
cd propval-mlops-a03
copy .env.example .env                      # local config (never commit .env)
pip install -r requirements.txt -r frontend/requirements.txt
```

> `requirements.txt` is shared by the Airflow image, the API image and local dev. `fastapi`/`pydantic`/`uvicorn`/`starlette`
> are pinned to the exact versions shipped in Astro Runtime 3.4-1, so installing them never downgrades Airflow's own web server.
> Streamlit is only needed on the laptop (`frontend/requirements.txt`).

---

## 1. Starter Kit — build Champion v1.0 (required before everything else)

Datasets and model binaries are **not committed** (ground rules), so a fresh clone must generate them:

```powershell
python include/ml/load_data.py --output-dir data --seed 42
python include/ml/train.py --data-path data/baseline_train.csv --model-name ridge --output-path artifacts/champion/model.joblib --seed 42
python include/ml/evaluate.py --model-path artifacts/champion/model.joblib --eval-path data/eval_holdout.csv --metrics-path artifacts/champion/metrics.json --model-version 1.0.0 --model-family Ridge --seed 42
```

**Check:** `data/` holds 4 CSVs (12,384 / 4,128 / 2,064 / 2,064 rows) and the last command prints
`RMSE: 0.7222 | MAE: 0.5281 | R2: 0.6165`.

---

## 2. Milestone 1 — Airflow with Astro

The root `Dockerfile` is the **FastAPI** image (assignment requirement), so Airflow is built from `Dockerfile.astro`
and started from that prebuilt image. A plain `astro dev start` would build the wrong Dockerfile.

```powershell
docker build -f Dockerfile.astro -t propval-airflow:3.4-1 .
astro dev start --image-name propval-airflow:3.4-1
```

- UI: **http://localhost:8080** (zero DAG import errors expected)
- `docker-compose.override.yml` mounts `./data` and `./artifacts` into the Airflow containers, so DAG outputs land in the repo folder and FastAPI serves the promoted champion directly.
- Restart: `astro dev restart --image-name propval-airflow:3.4-1` · Stop: `astro dev stop`
- See live build steps: `$env:BUILDKIT_PROGRESS="plain"` before `docker build`.

Run the DAGs (UI or CLI):

```powershell
astro dev run dags unpause retrain_and_promote_pipeline
astro dev run dags trigger retrain_and_promote_pipeline
astro dev run dags unpause batch_scoring_pipeline
astro dev run dags trigger batch_scoring_pipeline
```

**Check:** `artifacts/champion/metrics.json` shows the promoted `HistGradientBoostingRegressor` (R² 0.85), the old champion is
archived under `artifacts/archive/v<old_version>/`, `artifacts/batch_stats.json` exists and `artifacts/predictions/batch_<run_id>.csv` is written.

**Failure/retry demo (DAG 2):**
```powershell
Rename-Item data/incoming_scoring.csv incoming_scoring.csv.bak     # trigger DAG 2 -> check_inputs_and_model fails, retries x2
Rename-Item data/incoming_scoring.csv.bak incoming_scoring.csv     # restore -> trigger again -> clean recovery run
```

---

## 3. Milestone 2 — FastAPI, Streamlit, Test Client, Docker

> **Browse to `127.0.0.1`, never `0.0.0.0`.** `--host 0.0.0.0` tells the server to *listen* on all interfaces.
> Opening `http://0.0.0.0:8000` in a browser gives `ERR_ADDRESS_INVALID`, and changing the port doesn't help.

### 3.1 Start the API (Terminal 1)
```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
**Check:** log lines `Starting PropVal API in INFERENCE_MODE=local` and `Loaded Champion v<version> (<family>)`, then open
- http://127.0.0.1:8000/health → `{"status":"ok","model_loaded":true,"model_version":"..."}`
- http://127.0.0.1:8000/docs → Swagger lists all 6 endpoints

| Endpoint | Purpose |
| :--- | :--- |
| `GET /health` | readiness + loaded model version |
| `POST /predict` | one record → `predicted_median_value`, `model_version`, `latency_ms`, `inference_source` |
| `POST /predict/batch` | `{"records": [...]}` (1–50) → predictions + count/mean/min/max |
| `GET /model/info` | champion version, family, features, rmse/mae/r2, promoted_at |
| `GET /stats` | live request count + mean latency + Airflow `batch_stats.json` |
| `POST /model/reload` | hot-reload champion from disk (previous → new version) |

Invalid or missing fields (e.g. `MedInc <= 0`, latitude outside 32–42.5) → **HTTP 422** (Pydantic v2).
Each prediction is appended to `artifacts/prediction_log.jsonl` via `BackgroundTasks`.

Sample payload:
```powershell
python -c "from sklearn.datasets import fetch_california_housing; import json; d=fetch_california_housing(); print(json.dumps(dict(zip(d.feature_names, map(float, d.data[0])))))"
```

### 3.2 Start the frontend (Terminal 2)
```powershell
streamlit run frontend/app.py --server.port 8501
```
Open **http://localhost:8501**. The frontend only talks to FastAPI over HTTP (`API_BASE_URL`, default `http://127.0.0.1:8000`) and never loads the model.
Manual tests: valid prediction · `MedInc = -1` → 422 message · **Refresh Stats** (counter + Airflow summary) · **Reload Champion Model**.

### 3.3 Automated client (Terminal 3, API running)
```powershell
python client/test_client.py --base-url http://127.0.0.1:8000
```
**Check:** 9 `[PASS]` lines → `Summary: ALL CHECKS PASSED`.

### 3.4 Docker (stop local uvicorn first: port 8000)
```powershell
docker build -t propval-api:1.0 .
docker run -d -p 8000:8000 --name propval-api-test propval-api:1.0
docker ps
docker exec propval-api-test whoami          # -> appuser (non-root)
python client/test_client.py --base-url http://127.0.0.1:8000
docker stop propval-api-test; docker rm propval-api-test
```
The image is `python:3.12.3-slim`, runs as non-root `appuser`, and bakes in `artifacts/champion/` (so run Section 1 or DAG 1 first).

### Troubleshooting
| Symptom | Fix |
| :--- | :--- |
| `ERR_ADDRESS_INVALID` at `0.0.0.0:...` | Use `http://127.0.0.1:...` |
| `[WinError 10048]` on start | Port in use → `netstat -ano \| findstr :8000` → `Stop-Process -Id <PID>` |
| `FileNotFoundError: Champion model artifact not found` | Run Section 1 (or DAG 1) first. The API fails fast on purpose |
| `/stats` → `batch_stats: null` | Trigger `batch_scoring_pipeline` |
| `docker build` / `astro dev start` hangs | Check free disk space, run with `BUILDKIT_PROGRESS=plain`, retry on PyPI timeouts |

---

## 4. Milestone 3 — AWS (Free Tier)

_To be completed: `aws/sagemaker_train.py` (SageMaker training + serverless endpoint), EC2 `t3.micro` deployment with
`INFERENCE_MODE=sagemaker`, `aws/lambda_function.py` Function URL proxy, and teardown._

Environment variables for cloud mode (see `.env.example`): `INFERENCE_MODE=sagemaker`, `SAGEMAKER_ENDPOINT_NAME`, `AWS_REGION`.
Credentials come from the EC2 IAM role. Never commit them.

---

## Repository Layout

```
dags/            retrain_and_promote_pipeline.py, batch_scoring_pipeline.py
include/ml/      load_data.py, preprocess.py, train.py, evaluate.py
app/             main.py (FastAPI), schemas.py (Pydantic v2)
frontend/        app.py (Streamlit), requirements.txt
client/          test_client.py
aws/             sagemaker_train.py, lambda_function.py   (Milestone 3)
data/ artifacts/ generated at runtime (git-ignored except .gitkeep)
Dockerfile       FastAPI image       Dockerfile.astro   Airflow image
docker-compose.override.yml          mounts data/ + artifacts/ into Airflow
```

(a) Uvicorn Server Logs & Swagger UI (/docs)
Terminal: Terminal 1 (PowerShell in Assignment03_MLOps/)
Command:
powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
Browser URL: http://127.0.0.1:8000/docs
Description & Why:
a1_uvicorn_startup.png: Shows Uvicorn starting up and FastAPI's lifespan context manager loading the promoted Champion model (artifacts/champion/model.joblib) and metadata (artifacts/champion/metrics.json) into memory once at startup, failing fast if missing.
a2_swagger_docs_endpoints.png & a3_swagger_predict_try_it_out.png: Displays the auto-generated OpenAPI/Swagger UI confirming all six required endpoints (GET /health, POST /predict, POST /predict/batch, GET /model/info, GET /stats, POST /model/reload) and Pydantic v2 schema validation.
a4_uvicorn_request_logs.png: Confirms live HTTP 200 OK and 422 Unprocessable Entity responses served by Uvicorn.
(b) Slim Streamlit Frontend & Four Manual Test Cases
Terminal: Terminal 2 (while Terminal 1 FastAPI is running)
Command:
powershell
streamlit run frontend/app.py --server.port 8501
Browser URL: http://localhost:8501
Description & Why:
b0_streamlit_terminal.png: Confirms the decoupled Streamlit frontend is running independently on port 8501 and communicating strictly with FastAPI over HTTP (API_BASE_URL=http://127.0.0.1:8000) without importing joblib.
b1_frontend_valid_prediction.png (Test a — Valid Prediction): Submitting valid California Housing features calls POST /predict and displays the predicted median house value, active model_version, latency_ms, and inference_source: local.
b2_frontend_invalid_422.png (Test b — Invalid Input / 422 Handling): Submitting an out-of-range feature (MedInc <= 0) triggers FastAPI's Pydantic v2 validation, returning HTTP 422 and displaying a clean error message in the UI.
b3_frontend_stats_card.png (Test c — Live Stats & Batch Summary): Fetches GET /model/info and GET /stats to verify that the live total_predictions_served counter increments alongside the Airflow artifacts/batch_stats.json summary.
b4_frontend_reload_champion.png (Test d — Hot Reload): Clicking Reload Champion Model calls POST /model/reload, reloading the Champion model and metadata from disk into memory without restarting Uvicorn.
(c) Automated Client Verification & Async Audit Log
Terminal: Terminal 3 (while Terminal 1 FastAPI is running)
Commands:
powershell
python client/test_client.py --base-url http://127.0.0.1:8000
Get-Content artifacts/prediction_log.jsonl -Tail 5
Description & Why:
c_test_client_all_pass.png: Executes automated end-to-end checks against /health, /model/info, three valid /predict calls, one invalid /predict call (asserting HTTP 422), /predict/batch (3 records), /stats, and /model/reload, printing ALL CHECKS PASSED with status codes and latencies.
c2_async_audit_log.png: Verifies that FastAPI BackgroundTasks asynchronously appended JSON audit entries (timestamp, endpoint, model_version, latency_ms, predicted_value / batch_size) to artifacts/prediction_log.jsonl without blocking HTTP responses.
(d) Lean Non-Root Docker Container Verification
Terminals: Terminal 1 (build & run container after stopping local Uvicorn) and Terminal 2 (send requests to container)
Commands:
Terminal 1 (Build & Run):
powershell
docker build -t propval-api:1.0 .
docker run --rm -p 8000:8000 --name propval-api-test propval-api:1.0
Terminal 2 (Verify Container):
powershell
$body = python -c "from sklearn.datasets import fetch_california_housing; import json; d=fetch_california_housing(); print(json.dumps(dict(zip(d.feature_names, map(float, d.data[0])))))"
Invoke-RestMethod -Uri http://127.0.0.1:8000/predict -Method Post -ContentType "application/json" -Body $body
python client/test_client.py --base-url http://127.0.0.1:8000
Description & Why:
d1_docker_build.png & d2_docker_container_logs_startup.png: Shows the lean python:3.12.3-slim non-root (appuser) Docker image building with .dockerignore and booting Uvicorn inside the container with the Champion model loaded.
d3_docker_container_predict.png, d4_docker_container_test_client.png & d5_docker_container_request_logs.png: Proves the containerized FastAPI backend serves valid /predict requests and passes all test_client.py checks identically to local execution—confirming it is ready for Amazon EC2 deployment in Milestone 3.